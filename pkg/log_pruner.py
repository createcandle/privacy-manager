"""Makes old log data smaller, by replacing it with averages.

- Less than a month old: not changed.
- Over a month old: one point per day.
- Over a year old: one point per week (Monday to Sunday).
- Over two years old: one point per month.

How the data is kept safe:
- A day, week or month is always replaced in one database transaction. If the controller loses power halfway, then pruning can simply be started again.
- The work is divided into many short transactions, because the controller must be able to keep adding new data in the meantime.
- One of the existing points is changed into the average, instead of adding a new one. The controller expects that points are stored in chronological order.
- A period that has already been averaged is not touched, so pruning again changes nothing.

Something that is only on or off is averaged over time: 0.37 means that it was on for 37 percent of that day, week or month.
"""

import functools
import sqlite3
import threading
import time as time_module
from array import array
from bisect import bisect_right
from datetime import datetime, timedelta

print = functools.partial(print, flush=True)


TABLES = ('metricsNumber', 'metricsBoolean') # text can't be averaged

READ_ROWS = 100000 # how many database rows are looked at in one go
WRITE_ROWS = 20000 # roughly how many points are removed per transaction


def midnight(moment):
    return moment.replace(hour=0, minute=0, second=0, microsecond=0)


def months_ago(moment, months):
    """ The same day in an earlier month, or the last day of that month if it's shorter """
    total = moment.year * 12 + moment.month - 1 - months
    for day in range(moment.day, 0, -1):
        try:
            return moment.replace(year=total // 12, month=total % 12 + 1, day=day)
        except ValueError:
            pass


def to_ms(moment):
    return round(moment.timestamp() * 1000)


def get_cutoffs(now):
    """ Data before these moments becomes one point per month, week and day. They follow the calendar, so that only complete periods are averaged. """
    month = midnight(months_ago(now, 24)).replace(day=1)
    week = midnight(months_ago(now, 12))
    week -= timedelta(days=week.weekday())
    day = midnight(months_ago(now, 1))
    return month, week, day


class Calendar:
    """ Knows to which day each point belongs, and in which period that day ends up """

    def __init__(self, first, now):
        month_cutoff, week_cutoff, day_cutoff = get_cutoffs(now)
        self.end = to_ms(day_cutoff)
        self.days = [] # when each day starts, in milliseconds. Days can last 23 or 25 hours.
        self.periods = [] # for each day: the start and end of the period it belongs to
        self.averages = {} # which days are covered by an average with this date: (number of the first day, number after the last day)

        day = midnight(datetime.fromtimestamp(first / 1000)).replace(day=1) - timedelta(days=7) # so that the first week and month are complete
        while day < day_cutoff:
            if day < month_cutoff:
                start = day.replace(day=1)
                end = (start + timedelta(days=32)).replace(day=1)
            elif day < week_cutoff:
                start = max(day - timedelta(days=day.weekday()), month_cutoff) # a week can be split by the start of a month
                end = day - timedelta(days=day.weekday()) + timedelta(days=7)
            else:
                start = day
                end = day + timedelta(days=1)
            self.days.append(to_ms(day))
            self.periods.append((to_ms(start), to_ms(end)))
            day += timedelta(days=1)

        # Averages can be recognized by their date, which is exactly in the middle of the day, week or month
        self.find_averages(lambda day: day.day == 1)
        self.find_averages(lambda day: day.weekday() == 0)
        self.find_averages(lambda day: day.weekday() == 0 or day.day == 1, only_until_monday=True)


    def find_averages(self, is_start, only_until_monday=False):
        first = 0
        for number in range(1, len(self.days)):
            day = datetime.fromtimestamp(self.days[number] / 1000)
            if is_start(day):
                if not only_until_monday or day.weekday() == 0: # a week can be split by the start of a month
                    self.averages[(self.days[first] + self.days[number]) // 2] = (first, number)
                first = number


    def end_of_day(self, number):
        return self.days[number + 1] if number + 1 < len(self.days) else self.end


class Day:
    """ The points of one log on one day """

    __slots__ = ('rowids', 'dates', 'values', 'total', 'count')

    def __init__(self, is_boolean):
        self.rowids = array('q')
        self.dates = array('q') if is_boolean else None # only needed to find out how long something was on
        self.values = array('d') if is_boolean else None
        self.total = 0
        self.count = 0


UNKNOWN = -1


def share_of_time_on(day, day_start, day_end, state):
    """ For how much of the day something was on (0 to 1), and the state it had at the end.
        State is what it was before this day. That's None if nothing was measured before, or UNKNOWN if only an average is left of the previous day. """
    points = sorted(zip(day.dates, day.values))
    if state == UNKNOWN:
        # Most logs only get a new point if something changes, so then it must have been the opposite before the first point
        repeats = sum(1 for i in range(1, len(points)) if points[i][1] == points[i - 1][1])
        state = points[0][1] if repeats * 2 > len(points) else 1 - points[0][1]
    moment = start = points[0][0] if state is None else day_start
    on_time = 0
    for date, value in points:
        on_time += (state or 0) * (date - moment)
        moment = date
        state = value
    on_time += state * (day_end - moment)
    return on_time / max(1, day_end - start), state


def get_shares(days, calendar):
    """ For how much of each day something was on. This includes days without any points, if it's known that nothing changed. """
    shares = {}
    state = None
    number = min(days)
    while number < len(calendar.days):
        day = days.get(number)
        if day is None:
            if state != UNKNOWN:
                shares[number] = state
        else:
            date, value = day.dates[0], day.values[0]
            if len(day.dates) == 1 and (date in calendar.averages or date == (calendar.days[number] + calendar.end_of_day(number)) // 2):
                # This is the outcome of pruning. The middle of a week is also the middle of a day, so check if there are other points in that week.
                first, last = calendar.averages.get(date, (number, number + 1))
                if any(other != number and other in days for other in range(first, last)):
                    first, last = number, number + 1
                for covered in range(first, last):
                    shares[covered] = value
                number = last - 1
                state = value if value in (0, 1) else UNKNOWN
            else:
                shares[number], state = share_of_time_on(day, calendar.days[number], calendar.end_of_day(number), state)
        number += 1
    return shares


class PruningStopped(Exception):
    pass


class LogPruner:

    def __init__(self, handler):
        self.handler = handler
        self.lock = threading.Lock()
        self.busy = '' # 'check' or 'prune'
        self.progress = 0
        self.logs = None # the outcome of the last check
        self.message = ''
        self.error = ''


    def get_state(self):
        return {'busy': self.busy, 'progress': round(self.progress, 3), 'logs': self.logs, 'message': self.message, 'error': self.error}


    def start(self, action, log_ids=None):
        """ Starts checking or pruning in the background. Returns a message if that's not possible. """
        with self.lock:
            if self.busy:
                return 'Your logs are still being analyzed or simplified.'
            self.busy = action
            self.progress = 0
            self.message = ''
            self.error = ''
            if action == 'check':
                self.logs = None
        thread = threading.Thread(target=self.run, args=(action, log_ids))
        thread.daemon = True
        thread.start()
        return ''


    def run(self, action, log_ids):
        try:
            now = datetime.now()
            if action == 'check':
                self.logs = self.check(now)
            else:
                removed = self.prune(log_ids, now)
                self.logs = None
                self.message = 'Done. {:,} data points were removed.'.format(removed) if removed else 'There was nothing to remove.'
        except PruningStopped as ex:
            self.error = str(ex)
        except Exception as ex:
            print("Error while pruning: " + str(ex))
            self.error = 'Something went wrong: ' + str(ex)
        finally:
            self.busy = ''


    def open_database(self):
        return sqlite3.connect(self.handler.log_db_path, timeout=10)


    def get_limits(self, cutoff):
        """ Until when each log may be pruned. Data that still has to be printed is left alone. """
        limits = {}
        for log_id, settings in list(self.handler.persistent_data.get('print_logs', {}).items()):
            limits[int(log_id)] = min(cutoff, round(settings['since'] * 1000))
        return limits


    def read_table(self, db, table, now, log_ids, progress_start, progress_size):
        """ Divides all points that are old enough over days. Returns a dictionary with the days of each log, and the number of points per log.
            Reads the table in parts, because the controller can't save new data while it's being read. """
        counts = {}
        first, last_rowid = db.execute('SELECT min(date), max(rowid) FROM ' + table).fetchone()
        if last_rowid is None or first is None:
            return {}, counts, None
        calendar = Calendar(max(first, 0), now)
        limits = self.get_limits(calendar.end)
        is_boolean = table == 'metricsBoolean'
        logs = {} # log id -> number of the day -> Day

        rowid = 0
        while rowid <= last_rowid:
            self.check_running()
            rows = db.execute('SELECT rowid, id, date, value FROM ' + table + ' WHERE rowid>? AND rowid<=?', (rowid, rowid + READ_ROWS)).fetchall()
            for row, log_id, date, value in rows:
                if log_ids is not None and log_id not in log_ids:
                    continue
                counts[log_id] = counts.get(log_id, 0) + 1
                if type(date) not in (int, float) or date >= limits.get(log_id, calendar.end) or date < 0 or type(value) not in (int, float):
                    continue
                number = bisect_right(calendar.days, date) - 1
                days = logs.setdefault(log_id, {})
                day = days.get(number)
                if day is None:
                    day = days[number] = Day(is_boolean)
                day.rowids.append(row)
                if is_boolean:
                    day.dates.append(int(date))
                    day.values.append(min(1, max(0, value)))
                else:
                    day.total += value
                    day.count += 1
            rowid += READ_ROWS
            self.progress = progress_start + progress_size * min(1, rowid / last_rowid)

        return logs, counts, calendar


    def summarize(self, logs, calendar, is_boolean):
        """ Yields (changes, rowids to delete) for every period that needs work. Changes is a list of (rowid, date, value). """
        limits = self.get_limits(calendar.end) if logs else {}
        for log_id, days in logs.items():
            # Every day counts equally, no matter how many points it has. That way the outcome is the same if the days had already been averaged before.
            results = get_shares(days, calendar) if is_boolean else {number: day.total / day.count for number, day in days.items()}
            periods = {}
            for number in sorted(results.keys() | days.keys()):
                if calendar.periods[number][1] <= limits.get(log_id, calendar.end): # a period that has not been printed completely has to wait
                    periods.setdefault(calendar.periods[number], []).append(number)

            previous = None # the previous period, if it had points
            for (start, end), numbers in periods.items():
                rowids = sorted(rowid for number in numbers if number in days for rowid in days[number].rowids)
                known = [results[number] for number in numbers if number in results]
                date = (start + end) // 2
                value = round(sum(known) / len(known), 6)
                if rowids:
                    if previous:
                        yield previous[0], previous[1]
                    previous = None
                    if len(rowids) > 1 or (is_boolean and next(days[number].dates[0] for number in numbers if number in days) != date):
                        previous = ([(rowids[0], date, value)], rowids[1:], end, value)
                elif previous:
                    # Nothing changed during this period. Keep one more point if the previous average doesn't tell if it was on or off by then.
                    if previous[1] and previous[2] == start and previous[3] not in (0, 1) and value in (0, 1):
                        previous[0].append((previous[1].pop(0), date, value))
                    yield previous[0], previous[1]
                    previous = None
            if previous:
                yield previous[0], previous[1]


    def check(self, now):
        """ Counts what pruning would do to each log. Doesn't change anything. """
        logs = []
        db = self.open_database()
        try:
            known = dict(db.execute('SELECT id, descr FROM metricIds').fetchall())
            for index, table in enumerate(TABLES):
                found, counts, calendar = self.read_table(db, table, now, None, index / 2, 0.5)
                removed = {}
                for log_id, days in found.items():
                    removed[log_id] = sum(len(rowids) for changes, rowids in self.summarize({log_id: days}, calendar, table == 'metricsBoolean'))
                for log_id, count in removed.items():
                    if count and log_id in known:
                        logs.append({'id': log_id, 'name': known[log_id], 'data_type': table, 'before': counts[log_id], 'after': counts[log_id] - count})
            return logs
        finally:
            db.close()


    def prune(self, log_ids, now):
        """ Replaces the old data of these logs. Returns the number of points that were removed. """
        log_ids = set(int(log_id) for log_id in log_ids)
        removed = 0
        db = self.open_database()
        try:
            db.execute('PRAGMA secure_delete = ON') # overwrite the data in the file, instead of only marking it as deleted
            for index, table in enumerate(TABLES):
                logs, counts, calendar = self.read_table(db, table, now, log_ids, index / 2, 0.2)
                # In the order in which they are stored, so that each transaction only touches a small part of the file
                work = sorted(self.summarize(logs, calendar, table == 'metricsBoolean'), key=lambda item: item[0][0][0])
                del logs
                total = sum(len(changes) + len(rowids) for changes, rowids in work)
                done = 0
                batch = []
                batch_size = 0
                for position, (changes, rowids) in enumerate(work):
                    batch.append((changes, rowids))
                    batch_size += len(changes) + len(rowids)
                    if batch_size >= WRITE_ROWS or position == len(work) - 1:
                        self.check_running()
                        self.replace(db, table, batch, calendar.end)
                        removed += sum(len(rowids) for changes, rowids in batch)
                        done += batch_size
                        batch = []
                        batch_size = 0
                        self.progress = index / 2 + 0.2 + 0.3 * done / total
                        time_module.sleep(0.05) # gives the controller a chance to save new data
            return removed
        finally:
            db.close()


    def replace(self, db, table, batch, end):
        """ Changes the first point of each period into the average, and deletes the others. The value of something that is on or off can become a fraction, which SQLite allows. """
        try:
            db.execute('BEGIN IMMEDIATE')
            for changes, rowids in batch:
                for rowid, date, value in changes:
                    if db.execute('UPDATE ' + table + ' SET date=?, value=? WHERE rowid=? AND date<?', (date, value, rowid, end)).rowcount != 1:
                        raise PruningStopped('The data was changed by something else in the meantime. Please try again.')
                db.executemany('DELETE FROM ' + table + ' WHERE rowid=? AND date<?', ((rowid, end) for rowid in rowids))
            db.commit()
        except BaseException:
            db.rollback()
            raise


    def check_running(self):
        if not self.handler.running:
            raise PruningStopped('The addon was stopped.')
