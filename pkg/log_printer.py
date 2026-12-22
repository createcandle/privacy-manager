"""Prints logs on a schedule, to a PeriPage Bluetooth printer or to any printer that CUPS knows about.

Rules that protect the data:
- Only the period that was printed is ever deleted, never older or newer data.
- Data is only deleted once the printer (or CUPS) reports that the print is done. If anything is unclear the data is kept, and printed again later.
- Nothing is written to disk by the addon itself, and CUPS is told to forget the print job (and its copy of the pages) afterwards.
"""

import base64
import functools
import http.client
import io
import json
import math
import os
import re
import shlex
import socket
import sqlite3
import struct
import subprocess
import threading
import time as time_module
import urllib.parse
import zlib
from bisect import bisect_left
from datetime import datetime, timedelta

try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:
    print("Error: could not load Pillow library. Printing will not be possible.")

print = functools.partial(print, flush=True)


# In minutes. Every interval is counted from midnight. A month is handled separately.
INTERVALS = {'15min': 15, '1h': 60, '2h': 120, '4h': 240, '6h': 360, '12h': 720, '1d': 1440, '2d': 2880, '1w': 10080, '2w': 20160, '1m': 43200}

# Into how many graphs one period is divided if the user leaves that on automatic
AUTO_SECTIONS = {'15min': 1, '1h': 1, '2h': 1, '4h': 1, '6h': 1, '12h': 2, '1d': 4, '2d': 4, '1w': 7, '2w': 2, '1m': 4}
MAX_SECTIONS = 8
MAX_STRIPS = 24 # if prints were missed for a long time, then the graphs start to cover more time each

HELD_SECTIONS = 4 # how many graphs a log gets at most for everything that was saved up during quiet hours

ROWS_PER_PAGE = {'landscape': 8, 'portrait': 12} # graphs are always at least about 2 centimeters high

PAPER_SIZES = {'A4': (210, 297), 'Letter': (215.9, 279.4), 'A5': (148, 210)} # millimeters

MAX_SHEETS = 50 # for printing a period that the user chose
MAX_STEPS = 3000 # a graph is never divided into more moments in time than this, since more would not be visible on paper
MAX_ROWS = 400000 # how many points of a very large log are kept in memory, approximately

JOB_TIMEOUT = 30 * 60 # seconds that a print job may take before it's cancelled
# Every change on the page is saved immediately, so someone may still be busy choosing
SETTLE_TIME = 2 * 60 # seconds without scheduled prints after a change
UNDO_TIME = 10 * 60 # seconds in which a log that was switched off can be switched on again as if nothing happened
MAX_RETRIES = 5 # hourly attempts after a failed print. After that it's only tried again at the next scheduled moment.

PRINTER_PROBLEMS = ('media-empty', 'media-needed', 'media-jam', 'toner-empty', 'marker-supply-empty', 'door-open', 'cover-open', 'offline')



#
#  SCHEDULE
#
#  These functions use local time without timezone information, so that "midnight" stays midnight when daylight saving time starts or ends.
#

def period_start(moment, interval):
    """ The most recent moment at which this interval was due """
    midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    if interval == '1m':
        return midnight.replace(day=1)
    minutes = INTERVALS[interval]
    if minutes < 1440:
        passed = moment.hour * 60 + moment.minute
        return midnight + timedelta(minutes=passed - passed % minutes)
    days = minutes // 1440
    return midnight - timedelta(days=(midnight.toordinal() - 1) % days) # day 1 was a monday, so weeks start on monday


def next_period(moment, interval):
    """ The first moment after this one at which this interval is due """
    start = period_start(moment, interval)
    if interval == '1m':
        return (start + timedelta(days=32)).replace(day=1)
    return start + timedelta(minutes=INTERVALS[interval])


def make_strips(start, end, interval, sections):
    """ Divides the time between start and end into sections of equal duration, which will each become one graph.
        Sections follow the clock, so a day in four sections always becomes night, morning, afternoon and evening. """
    first = period_start(start, interval)
    boundaries = [first]
    while boundaries[-1] < end and len(boundaries) <= MAX_STRIPS:
        boundaries.append(next_period(boundaries[-1], interval))

    strips = []
    if boundaries[-1] >= end and (len(boundaries) - 1) * sections <= MAX_STRIPS:
        for begin, finish in zip(boundaries, boundaries[1:]):
            duration = (finish - begin) / sections
            strips += [(begin + duration * i, begin + duration * (i + 1)) for i in range(sections)]
    else:
        duration = (end - first) / MAX_STRIPS
        strips = [(first + duration * i, first + duration * (i + 1)) for i in range(MAX_STRIPS)]
    return [strip for strip in strips if strip[1] > start and strip[0] < end]


def is_quiet(moment, quiet):
    """ Quiet hours can run past midnight """
    if not quiet['enabled']:
        return False
    if quiet['start'] < quiet['end']:
        return quiet['start'] <= moment.hour < quiet['end']
    return moment.hour >= quiet['start'] or moment.hour < quiet['end']


def after_quiet(moment, quiet):
    """ Returns this moment, or the end of the quiet hours if it falls inside them """
    if not is_quiet(moment, quiet):
        return moment
    end = moment.replace(hour=quiet['end'], minute=0, second=0, microsecond=0)
    return end if end > moment else end + timedelta(days=1)


def get_print_strips(settings, start, end):
    """ The graphs for one log. If prints were saved up during quiet hours, then those periods are combined into a few graphs, to save paper. """
    sections = get_layout(settings)[0]
    strips = make_strips(start, end, settings['interval'], sections)
    limit = max(HELD_SECTIONS, sections)
    if settings.get('held') and len(strips) > limit:
        first = period_start(start, settings['interval'])
        duration = (end - first) / limit
        strips = [(first + duration * i, first + duration * (i + 1)) for i in range(limit)]
        strips = [strip for strip in strips if strip[1] > start]
    return strips


def get_layout(settings):
    """ Returns the number of sections and the orientation, with "automatic" filled in """
    sections = settings['sections'] or AUTO_SECTIONS[settings['interval']]
    orientation = settings['orientation']
    if orientation == 'auto':
        orientation = 'portrait' if sections > 4 else 'landscape'
    return sections, orientation


def divide_over_pages(items):
    """ items is a list of dictionaries with settings and strips. Returns a list of (orientation, [(item, strip), ..]) pages.
        Logs only share a page if they allow it, and have the same interval and orientation. The interval doesn't matter for prints that were saved up during quiet hours. """
    groups = {}
    for index, item in enumerate(items):
        orientation = get_layout(item['settings'])[1]
        key = ('held' if item['settings'].get('held') else item['settings']['interval'], orientation) if item['settings']['share'] else index
        groups.setdefault(key, (orientation, []))[1].append(item)

    pages = []
    for orientation, group in groups.values():
        limit = group[0].get('graphs_per_page') or ROWS_PER_PAGE[orientation]
        page = []
        for item in group:
            if page and len(page) + len(item['strips']) > limit: # keep the graphs of one log together
                pages.append((orientation, page))
                page = []
            for strip in item['strips']:
                if len(page) == limit:
                    pages.append((orientation, page))
                    page = []
                page.append((item, strip))
        if page:
            pages.append((orientation, page))
    return pages



#
#  DRAWING
#

def load_font(size):
    for path in ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 'DejaVuSans.ttf'):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    return ImageFont.load_default(size)


def format_number(value):
    text = '{:.2f}'.format(value).rstrip('0').rstrip('.')
    return '0' if text == '-0' else text


def format_period(start, end):
    if start.date() == end.date() or end == start.replace(hour=0, minute=0) + timedelta(days=1):
        text = start.strftime('%a %-d %b %Y, %H:%M') + ' - ' + ('24:00' if end.date() != start.date() else end.strftime('%H:%M'))
        if end - start == timedelta(hours=6) and start.hour % 6 == 0 and start.minute == 0:
            text += ' (' + ('night', 'morning', 'afternoon', 'evening')[start.hour // 6] + ')'
        return text
    return start.strftime('%a %-d %b %Y, %H:%M') + ' - ' + end.strftime('%a %-d %b %Y, %H:%M')


def value_ticks(low, high, count):
    """ Round numbers for the vertical axis """
    rough = (high - low) / max(1, count)
    magnitude = 10 ** math.floor(math.log10(rough))
    step = next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= rough * 0.999)
    first = math.ceil(low / step - 1e-9)
    return [(first + i) * step for i in range(int(math.floor(high / step + 1e-9)) - first + 1)]


def time_ticks(start, end, room_for):
    """ Round moments for the horizontal axis, and how to write them. room_for is how many labels fit. """
    minutes = (end - start).total_seconds() / 60
    if minutes > 100 * 1440: # the start of months
        months = minutes / 43200
        step = next((s for s in (1, 2, 3, 6, 12, 24, 60) if months / s <= room_for), 120)
        month = start.year * 12 + start.month - 1
        month -= month % step
        ticks = []
        while month // 12 <= end.year:
            tick = datetime(month // 12, month % 12 + 1, 1)
            if start <= tick <= end:
                ticks.append(tick)
            month += step
        return ticks, '%b %Y'
    step = next((s for s in (1, 5, 10, 15, 30, 60, 120, 180, 240, 360, 720, 1440, 2880, 7200, 14400) if minutes / s <= room_for and (s >= 1440 or minutes <= 2880)), 43200)
    tick = start.replace(hour=0, minute=0, second=0, microsecond=0)
    ticks = []
    while tick <= end:
        if tick >= start:
            ticks.append(tick)
        tick += timedelta(minutes=step)
    return ticks, '%-d %b' if minutes > 45 * 1440 else '%a %-d' if step >= 1440 else '%H:%M'


def thin_out(points):
    """ points is a list of (x,y) pixels. Keeps the first, lowest, highest and last point of every pixel column, so that short peaks always stay visible. """
    result = []
    column = []
    for point in points + [None]:
        if column and (point is None or point[0] != column[0][0]):
            wanted = {0, len(column) - 1, min(range(len(column)), key=lambda i: column[i][1]), max(range(len(column)), key=lambda i: column[i][1])}
            result += [column[i] for i in sorted(wanted)]
            column = []
        column.append(point)
    return result


def get_averaged_period(rows, index):
    """ Pruning replaces the points of a day, week or month by one average, exactly in the middle of that period (see log_pruner.py).
        Returns the start and end of that period in milliseconds, or None if this is a normal point. """
    date = rows[index][0]
    if date % 60000: # a quick way to skip nearly all normal points
        return None
    day = datetime.fromtimestamp(date / 1000).replace(hour=0, minute=0, second=0, microsecond=0)
    month = day.replace(day=1)
    next_month = (month + timedelta(days=32)).replace(day=1)
    monday = day - timedelta(days=day.weekday())
    week_end = monday + timedelta(days=7)
    for start, end in ((month, next_month), (monday, week_end), (max(monday, month), week_end), (day, day + timedelta(days=1))): # a week can be split by the start of a month
        start, end = round(start.timestamp() * 1000), round(end.timestamp() * 1000)
        if date == (start + end) // 2:
            # The middle of a week or month is also the middle of a day, so check that it's the only point
            if (index == 0 or rows[index - 1][0] < start) and (index == len(rows) - 1 or rows[index + 1][0] >= end):
                return start, end
    return None


def get_on_off_parts(rows, end):
    """ For something that is on or off: a list of (start, end, value, end of the averaged period or None) """
    periods = [get_averaged_period(rows, index) for index in range(len(rows))]
    starts = [period[0] if period else row[0] for row, period in zip(rows, periods)]
    return [(start, finish, row[1], period[1] if period else None) for start, finish, row, period in zip(starts, starts[1:] + [end], rows, periods)]


def get_changes(rows, before=None):
    """ When something was really switched on or off. Some devices also store a point if nothing changed.
        rows is a list of (date, value), and before is the value before that, if it's known. """
    changes = [row[0] for previous, row in zip(rows, rows[1:]) if row[1] != previous[1]]
    if rows and before is None and len(changes) == len(rows) - 1: # this device only stores changes, so the first point is one too
        changes.insert(0, rows[0][0])
    elif rows and before is not None and before != rows[0][1]:
        changes.insert(0, rows[0][0])
    return changes


def describe_on_off(parts, changes, start, end):
    """ The text above the graph of something that is on or off. If the data was pruned then it's no longer known how often it changed, only for how long it was on. """
    total = on = 0
    averaged = False
    for begin, finish, value, averaged_until in parts:
        if averaged_until is not None:
            if 0 < value < 1: # after an average it's unknown if it was on or off, until the next point
                finish = min(finish, averaged_until)
            if begin < end and finish > start and (averaged_until > start or not changes):
                averaged = True
        overlap = max(0, min(finish, end) - max(begin, start))
        total += overlap
        on += overlap * value
    if averaged and total:
        share = on / total
        if 0 < share < 0.01:
            return 'On less than 1% of the time'
        if 0.99 < share < 1:
            return 'On more than 99% of the time'
        return 'On ' + str(round(share * 100)) + '% of the time'
    if not changes:
        return 'No changes' if total else 'No measurements'
    return '1 change' if changes == 1 else str(changes) + ' changes'


def find_row(rows, timestamp):
    """ The position of the first point at or after this moment """
    return bisect_left(rows, timestamp * 1000, key=lambda row: row[0])


def draw_strip(image, box, item, strip, dpi):
    """ Draws one graph, with its title and axes, inside the box (left, top, right, bottom) of a black and white image """
    draw = ImageDraw.Draw(image)
    left, top, right, bottom = box
    pt = dpi / 72
    font = load_font(round(9 * pt))
    small = load_font(round(7 * pt))
    line = max(1, round(0.5 * pt))
    start, end = strip
    start_ts, end_ts = start.timestamp(), end.timestamp()
    rows = item['rows']
    if 'summaries' in item: # some points of a very large log were left out, so this was counted earlier
        count, total, lowest, highest = item['summaries'][strip]
    else:
        inside = [value for moment, value in rows[find_row(rows, start_ts):find_row(rows, end_ts)]]
        count, total, lowest, highest = len(inside), sum(inside), min(inside, default=0), max(inside, default=0)
    is_boolean = item['table'] == 'metricsBoolean'

    # Title, period and statistics. On one line if that fits.
    if is_boolean:
        statistics = describe_on_off(item['parts'], bisect_left(item['changes'], end_ts * 1000) - bisect_left(item['changes'], start_ts * 1000), start_ts * 1000, end_ts * 1000)
    elif not count:
        statistics = 'No measurements'
    else:
        statistics = 'min ' + format_number(lowest) + '   average ' + format_number(total / count) + '   max ' + format_number(highest) + '   (' + str(count) + 'x measured)'
    unit = item['settings'].get('unit', '')
    title = item['settings']['title'] + (' (' + unit + ')' if unit else '')
    while len(title) > 10 and draw.textlength(title, font=font) > right - left:
        title = title[:-4] + '...'
    gap = 14 * pt
    period = format_period(start, end)
    lines = [[(title, font)]]
    for text in (period, statistics):
        used = sum(draw.textlength(t, font=f) + gap for t, f in lines[-1])
        if used + draw.textlength(text, font=small) > right - left:
            lines.append([])
        lines[-1].append((text, small))
    y = top
    for parts in lines:
        x = left
        for text, text_font in parts:
            draw.text((x, y + 9 * pt), text, font=text_font, fill=0, anchor='ls')
            x += draw.textlength(text, font=text_font) + gap
        y += 11 * pt

    # The vertical axis is the same for all graphs of a log, so that they can be compared
    low, high = item['low'], item['high']
    plot_top, plot_bottom = round(y + 2 * pt), round(bottom - 11 * pt)
    if is_boolean:
        ticks = [(0, 'off'), (1, 'on')]
        if any(part[3] is not None for part in item['parts']):
            ticks.insert(1, (0.5, '50%'))
        rows = [(part[0], part[2]) for part in item['parts']] # draw averages from the start of their period
    else:
        ticks = [(value, format_number(value)) for value in value_ticks(low, high, max(2, min(5, (plot_bottom - plot_top) / (14 * pt))))]
    plot_left = round(left + max([draw.textlength(text, font=small) for value, text in ticks] + [10 * pt]) + 4 * pt)
    plot_right = round(right)
    width, height = plot_right - plot_left, plot_bottom - plot_top

    def to_y(value):
        return round((height - 1) * (1 - (value - low) / (high - low)))

    def to_x(timestamp):
        return round((width - 1) * (timestamp - start_ts) / (end_ts - start_ts))

    # The graph is drawn on its own image, so that lines that come from outside of this period are cut off
    plot = Image.new('1', (width, height), 1)
    plot_draw = ImageDraw.Draw(plot)
    for value, text in ticks:
        y = to_y(value)
        for x in range(0, width, max(2, round(3 * pt))):
            plot_draw.line((x, y, x + line, y), fill=0, width=line)
        draw.text((plot_left - 3 * pt, plot_top + y), text, font=small, fill=0, anchor='rm')

    label_width = draw.textlength('00:00 00', font=small)
    moments, time_format = time_ticks(start, end, max(2, width / (label_width * 1.4)))
    for moment in moments:
        x = to_x(moment.timestamp())
        for y in range(0, height, max(2, round(3 * pt))):
            plot_draw.line((x, y, x, y + line), fill=0, width=line)
        text = moment.strftime(time_format)
        half = draw.textlength(text, font=small) / 2
        draw.text((min(max(plot_left + x, plot_left + half), plot_right - half), plot_bottom + 9 * pt), text, font=small, fill=0, anchor='ms')

    # Include one measurement from before and after this period, so that the line continues over the sections
    first, last = find_row(rows, start_ts), find_row(rows, end_ts)
    points = [(to_x(moment / 1000), to_y(value)) for moment, value in rows[max(0, first - 1):last + 1]]
    thick = max(2, round(0.9 * pt))
    if is_boolean and points:
        stepped = []
        for point in points:
            if stepped:
                stepped.append((point[0], stepped[-1][1]))
            stepped.append(point)
        if last == len(rows): # the last known state continues until the end of what was printed
            stepped.append((min(width, to_x(item['end'].timestamp())), stepped[-1][1]))
        points = stepped
    points = thin_out(points)
    if len(points) > 1:
        plot_draw.line(points, fill=0, width=thick, joint='curve')
    if count <= 60 and not is_boolean: # show the individual measurements
        size = 1.4 * pt
        for x, y in points:
            plot_draw.ellipse((x - size, y - size, x + size, y + size), fill=0)
    image.paste(plot, (plot_left, plot_top))
    draw.rectangle((plot_left, plot_top, plot_right - 1, plot_bottom - 1), outline=0, width=line)


def draw_page(page, number, total, paper, dpi, printed_at):
    """ Returns a black and white image in portrait orientation, since that is how paper goes through a printer """
    orientation, strips = page
    mm = dpi / 25.4
    width, height = PAPER_SIZES[paper]
    if orientation == 'landscape':
        width, height = height, width
    image = Image.new('1', (round(width * mm), round(height * mm)), 1)
    margin = 12 * mm
    footer = 6 * mm
    row_height = min(100 * mm, (image.height - 2 * margin - footer) / len(strips)) if orientation == 'portrait' else (image.height - 2 * margin - footer) / len(strips)
    for index, (item, strip) in enumerate(strips):
        top = margin + index * row_height
        draw_strip(image, (margin, top, image.width - margin, top + row_height - 2 * mm), item, strip, dpi)
    text = 'Printed by Candle Privacy Manager on ' + printed_at.strftime('%-d %b %Y at %H:%M') + ' - page ' + str(number) + ' of ' + str(total)
    ImageDraw.Draw(image).text((margin, image.height - margin), text, font=load_font(round(7 * dpi / 72)), fill=0, anchor='ls')
    return image.transpose(Image.Transpose.ROTATE_90) if orientation == 'landscape' else image


def draw_roll(item, dpi=230, paper_width=576):
    """ Draws all the graphs of a log below each other for a PeriPage printer, which uses a roll of paper.
        The dpi is lower than what the printer really has, to make the text smaller. """
    orientation = get_layout(item['settings'])[1]
    size = (1400, paper_width) if orientation == 'landscape' else (paper_width, 330)
    images = []
    for strip in item['strips']:
        image = Image.new('1', size, 1)
        draw_strip(image, (4, 4, size[0] - 8, size[1] - 8), item, strip, dpi)
        images.append(image.transpose(Image.Transpose.ROTATE_90) if orientation == 'landscape' else image)
    roll = Image.new('1', (paper_width, sum(image.height for image in images)), 1)
    y = 0
    for image in images:
        roll.paste(image, (0, y))
        y += image.height
    return roll


def make_pdf(images, paper):
    """ images can be a generator, so that only one uncompressed page is in memory at a time """
    points = [size * 72 / 25.4 for size in PAPER_SIZES[paper]]
    objects = [b'<</Type/Catalog/Pages 2 0 R>>', None]
    kids = []
    for image in images:
        pixels = zlib.compress(image.convert('1').tobytes(), 6)
        content = 'q {:.2f} 0 0 {:.2f} 0 0 cm /I Do Q'.format(*points).encode()
        number = len(objects) + 1
        kids.append('{} 0 R'.format(number))
        objects.append('<</Type/Page/Parent 2 0 R/MediaBox[0 0 {:.2f} {:.2f}]/Resources<</XObject<</I {} 0 R>>>>/Contents {} 0 R>>'.format(points[0], points[1], number + 1, number + 2).encode())
        objects.append('<</Type/XObject/Subtype/Image/Width {}/Height {}/ColorSpace/DeviceGray/BitsPerComponent 1/Filter/FlateDecode/Length {}>>stream\n'.format(image.width, image.height, len(pixels)).encode() + pixels + b'\nendstream')
        objects.append('<</Length {}>>stream\n'.format(len(content)).encode() + content + b'\nendstream')
    objects[1] = '<</Type/Pages/Kids[{}]/Count {}>>'.format(' '.join(kids), len(kids)).encode()

    pdf = b'%PDF-1.4\n'
    offsets = []
    for index, data in enumerate(objects):
        offsets.append(len(pdf))
        pdf += str(index + 1).encode() + b' 0 obj\n' + data + b'\nendobj\n'
    xref = len(pdf)
    pdf += 'xref\n0 {}\n0000000000 65535 f \n'.format(len(objects) + 1).encode()
    pdf += b''.join('{:010d} 00000 n \n'.format(offset).encode() for offset in offsets)
    return pdf + 'trailer\n<</Size {}/Root 1 0 R>>\nstartxref\n{}\n%%EOF\n'.format(len(objects) + 1, xref).encode()



#
#  CUPS
#

class PrintError(Exception):
    """ The message is shown to the user """


def run_cups_command(command, data=None, timeout=20):
    environment = dict(os.environ, LC_ALL='C')
    environment.pop('LD_LIBRARY_PATH', None)
    return subprocess.run(command, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, env=environment)


def get_cups_printers():
    """ Lists all printers that CUPS knows about, including network printers it discovered by itself """
    printers = []
    try:
        names = run_cups_command(['lpstat', '-e']).stdout.decode('utf-8', 'replace').split()
    except Exception as ex: # CUPS is not installed, or doesn't respond
        print("Could not get a list of printers from CUPS: " + str(ex))
        return printers
    for name in names:
        options = {}
        try:
            for part in shlex.split(run_cups_command(['lpoptions', '-p', name]).stdout.decode('utf-8', 'replace')):
                key, _, value = part.partition('=')
                options[key] = value
        except Exception as ex:
            print("Could not get printer details from CUPS: " + str(ex))
        uri = options.get('device-uri', '')
        printers.append({
            'name': name,
            'title': options.get('printer-info') or name,
            'raw': 'raw printer' in options.get('printer-make-and-model', '').lower(),
            'confirms': uri.startswith(('ipp:', 'ipps:')) or '_ipp' in uri, # these printers tell CUPS when the pages have come out
            'uri': uri,
        })
    return printers


def get_announced_printers():
    """ Returns the host names and IP addresses of the printers that announce themselves on the network, by the name they announce """
    announced = {}
    try:
        output = run_cups_command(['avahi-browse', '-rtp', '_ipp._tcp'], timeout=10).stdout.decode('utf-8', 'replace')
    except Exception as ex: # Avahi is not installed, or doesn't respond
        print("Could not look for printers on the network: " + str(ex))
        return announced
    for line in output.splitlines():
        parts = line.split(';') # =;eth0;IPv4;name;type;domain;host name;address;port;details
        if len(parts) > 8 and parts[0] == '=':
            # Special characters in the name are written as a backslash with their decimal number, or just with a backslash
            name = re.sub(rb'\\(\d{3}|.)', lambda match: bytes([int(match.group(1)) % 256]) if len(match.group(1)) == 3 else match.group(1), parts[3].encode('utf-8'))
            announced.setdefault(name.decode('utf-8', 'replace'), set()).update([parts[6].lower(), parts[7].lower()])
    return announced


def mark_duplicate_printers(printers):
    """ Candle's Power Settings addon adds network printers to CUPS too, but without a driver, so the same printer can be in the list twice.
        The one without a driver is only marked as a duplicate if it's certain that it's the same printer as one that can be used. """
    raw = {}
    for printer in printers:
        match = re.match(r'socket://([^/:?]+)(:9100)?/?$', printer['uri'])
        if printer['raw'] and match:
            raw[match.group(1).lower()] = printer
    names = [urllib.parse.unquote(printer['uri'].split('://')[-1]).split('._ipp')[0] for printer in printers if not printer['raw'] and '._ipp' in printer['uri']]
    if not raw or not names:
        return
    announced = get_announced_printers()
    for address, printer in raw.items():
        found = [name for name, addresses in announced.items() if address in addresses]
        if len(found) == 1 and found[0] in names: # a print server can have several printers on the same address
            printer['duplicate'] = True


def get_paper_size(name):
    try:
        options = run_cups_command(['lpoptions', '-p', name, '-l']).stdout.decode('utf-8', 'replace')
        match = re.search(r'^PageSize.*?\*([^\s.]+)', options, re.MULTILINE)
        if match and match.group(1) in PAPER_SIZES:
            return match.group(1)
    except Exception as ex:
        print("Could not get the paper size from CUPS: " + str(ex))
    return 'A4'


def submit_cups_job(name, pdf, paper):
    """ The PDF is sent directly to CUPS, and the job gets a neutral name, since CUPS may log it """
    try:
        result = run_cups_command(['lp', '-d', name, '-t', 'Privacy Manager', '-o', 'media=' + paper, '-o', 'job-sheets=none', '-'], pdf, 120)
    except Exception as ex:
        raise PrintError('Could not send the pages to the printer: ' + str(ex))
    match = re.search(r'request id is \S+-(\d+)', result.stdout.decode('utf-8', 'replace'))
    if result.returncode != 0 or not match:
        raise PrintError('The printer did not accept the pages. ' + result.stderr.decode('utf-8', 'replace').strip())
    return int(match.group(1))


def forget_cups_job(job_id):
    """ Cancels the job if it's not done yet, and removes it from the history of CUPS, including the copy of the pages """
    try:
        result = run_cups_command(['cancel', '-x', str(job_id)])
        if result.returncode == 0:
            return True
        print("CUPS could not forget the print job: " + result.stderr.decode('utf-8', 'replace').strip())
    except Exception as ex:
        print("CUPS could not forget the print job: " + str(ex))
    return False


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path):
        http.client.HTTPConnection.__init__(self, 'localhost', timeout=20)
        self.socket_path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


def get_cups_job(job_id):
    """ Asks CUPS about a print job, using the Internet Printing Protocol. The command line tools can't tell if a job succeeded.
        Returns a dictionary with lists, or None if CUPS doesn't know the job. """
    def attribute(tag, name, value):
        return struct.pack('>BH', tag, len(name)) + name + struct.pack('>H', len(value)) + value

    request = struct.pack('>BBHI', 1, 1, 0x0009, 1) + b'\x01' # Get-Job-Attributes
    request += attribute(0x47, b'attributes-charset', b'utf-8') + attribute(0x48, b'attributes-natural-language', b'en')
    request += attribute(0x45, b'job-uri', b'ipp://localhost/jobs/' + str(job_id).encode())
    request += attribute(0x42, b'requesting-user-name', (os.environ.get('USER') or 'pi').encode())
    for index, name in enumerate((b'job-state', b'job-state-reasons', b'job-printer-state-reasons')):
        request += attribute(0x44, b'requested-attributes' if index == 0 else b'', name)
    request += b'\x03'

    server = os.environ.get('CUPS_SERVER', '')
    paths = [server] if server.startswith('/') else ['/run/cups/cups.sock', '/var/run/cupsd', '/private/var/run/cupsd']
    path = next((p for p in paths if os.path.exists(p)), None)
    connection = UnixConnection(path) if path else http.client.HTTPConnection('localhost', 631, timeout=20)
    try:
        connection.request('POST', '/jobs/', request, {'Content-Type': 'application/ipp'})
        response = connection.getresponse()
        data = response.read()
    finally:
        connection.close()
    if response.status != 200:
        raise OSError('CUPS responded with status ' + str(response.status))

    status = struct.unpack('>H', data[2:4])[0]
    if status == 0x0406: # not found
        return None
    if status >= 0x0100:
        raise OSError('CUPS responded with IPP status ' + hex(status))
    result = {}
    position = 8
    name = ''
    while position < len(data) and data[position] != 0x03:
        tag = data[position]
        position += 1
        if tag < 0x10: # start of a new group
            continue
        length = struct.unpack('>H', data[position:position + 2])[0]
        if length:
            name = data[position + 2:position + 2 + length].decode()
        position += 2 + length
        length = struct.unpack('>H', data[position:position + 2])[0]
        value = data[position + 2:position + 2 + length]
        position += 2 + length
        result.setdefault(name, []).append(struct.unpack('>i', value)[0] if tag in (0x21, 0x23) else value.decode('utf-8', 'replace'))
    return result


def judge_cups_job(job):
    """ Returns 'busy', 'printed', or a sentence that explains what went wrong """
    if job is None:
        return 'CUPS no longer knows what happened to the print.'
    state = job.get('job-state', [0])[0]
    if state == 7:
        return 'The print was cancelled.'
    if state == 8:
        return 'The printer could not print the pages.'
    if state != 9:
        return 'busy'
    if any('error' in reason or 'cancel' in reason or 'abort' in reason for reason in job.get('job-state-reasons', [])):
        return 'The print finished with errors.'
    for reason in job.get('job-printer-state-reasons', []):
        problem = re.sub(r'-(error|report|warning)$', '', reason)
        if problem in PRINTER_PROBLEMS and (problem == 'offline' or not reason.endswith(('-report', '-warning'))):
            return 'The printer reported a problem: ' + problem.replace('-', ' ') + '.'
    return 'printed'



#
#  LOG PRINTER
#

class LogPrinter:
    """ Remembers which logs should be printed, and prints them when it's time """

    def __init__(self, handler):
        self.handler = handler
        self.data = handler.persistent_data
        self.lock = threading.RLock() # held while settings or the state of the print job change, but not during printing
        self.request = None # set to 'now', 'period' or 'test' if the user wants to print something
        self.period = None # which period of which log
        self.busy = False
        self.message = '' # result of the last print
        self.settled = 0 # nothing is printed on schedule before this moment

        # The old version printed and deleted one log at a time. That setting must never cause a print on a newly selected printer.
        if 'print_logs' not in self.data:
            self.data['printer'] = ''
            self.data['print_logs'] = {}
            self.data['print_job'] = None
            self.data['printer_interval'] = 'none'
            handler.save_persistent_data()
        if 'print_quiet' not in self.data:
            self.data['print_quiet'] = {'enabled': False, 'start': 22, 'end': 8} # whole hours


    def start(self):
        thread = threading.Thread(target=self.run)
        thread.daemon = True
        thread.start()


    def run(self):
        time_module.sleep(10)
        while self.handler.running:
            try:
                self.tick(datetime.now())
            except Exception as ex:
                print("Error in log printer: " + str(ex))
            time_module.sleep(3)


    # DATABASE

    def open_database(self):
        return sqlite3.connect(self.handler.log_db_path, timeout=10)


    def get_logs(self):
        """ All logs, with the kind of data they hold. Reads each table only once, because there can be millions of points. """
        db = self.open_database()
        try:
            types = {}
            for table in ('metricsOther', 'metricsBoolean', 'metricsNumber'):
                for row in db.execute('SELECT DISTINCT id FROM ' + table):
                    types[row[0]] = table
            logs = []
            for log_id, descr, max_age in db.execute('SELECT id, descr, maxAge FROM metricIds'):
                logs.append({'id': str(log_id), 'descr': descr, 'max_age': max_age, 'data_type': types.get(log_id, 'none')})
            return logs
        finally:
            db.close()


    def load_item(self, db, log_id, settings, start, end):
        """ Gets the data of one log for a period. Returns None if there is nothing to print. """
        for table in ('metricsNumber', 'metricsBoolean'):
            rows = db.execute('SELECT date, value, rowid FROM ' + table + ' WHERE id=? AND date>=? AND date<? AND value IS NOT NULL ORDER BY date',
                              (int(log_id), round(start.timestamp() * 1000), round(end.timestamp() * 1000))).fetchall()
            if rows:
                values = [row[1] for row in rows]
                low, high = min(values), max(values)
                if table == 'metricsBoolean':
                    low, high = -0.15, 1.15
                else:
                    padding = (high - low) * 0.05 or max(abs(high) * 0.05, 1)
                    low, high = low - padding, high + padding
                parts = get_on_off_parts(rows, round(end.timestamp() * 1000)) if table == 'metricsBoolean' else None
                return {'id': log_id, 'settings': settings, 'table': table, 'parts': parts, 'changes': get_changes(rows) if parts else None, 'low': low, 'high': high, 'start': start, 'end': end,
                        'rows': [row[:2] for row in rows], 'last_rowid': max(row[2] for row in rows),
                        'strips': get_print_strips(settings, start, end)}
        return None


    def check_period(self, wanted):
        """ Checks what the user wants to print of a single log. Raises a ValueError if something is wrong. """
        result = {
            'log_id': str(int(wanted['log_id'])),
            'start': int(wanted['start']), # milliseconds
            'end': min(int(wanted['end']), round(datetime.now().timestamp() * 1000) - 2000), # leave some time for new points to reach the database
            'sheets': int(wanted['sheets']),
            'graphs': int(wanted['graphs']),
            'orientation': str(wanted['orientation']),
            'delete': wanted.get('delete') is True,
            'title': str(wanted.get('title', ''))[:200],
            'unit': str(wanted.get('unit', ''))[:30],
        }
        if self.data['printer'] == 'peripage': # a roll of paper has no sheets
            result['sheets'] = 1
        if result['orientation'] not in ROWS_PER_PAGE or not 1 <= result['sheets'] <= MAX_SHEETS or not 1 <= result['graphs'] <= ROWS_PER_PAGE[result['orientation']]:
            raise ValueError('Invalid print settings')
        if result['start'] < 0 or result['end'] <= result['start']:
            raise ValueError('The end of the period should be after the start, and the start can not be in the future.')
        if (result['end'] - result['start']) / (result['sheets'] * result['graphs']) < 60000:
            raise ValueError('This period is too short for that many graphs.')
        return result


    def load_period(self, period):
        """ Gets the data of one log for the period that the user chose, divided over the sheets. Returns None if there is nothing to print.
            A log can have over a million points. Those are read one by one, and only the first, lowest, highest and last point of each small step in time is kept. """
        start, end = period['start'], period['end']
        amount = period['sheets'] * period['graphs']
        edges = [start + (end - start) * i // amount for i in range(amount + 1)]
        moments = [datetime.fromtimestamp(edge / 1000) for edge in edges]
        strips = list(zip(moments, moments[1:]))
        steps = max(50, min(MAX_STEPS, MAX_ROWS // 4 // amount))
        db = self.open_database()
        try:
            db.execute('PRAGMA temp_store = MEMORY') # never write a sorted copy of the data to the disk
            descr = db.execute('SELECT descr FROM metricIds WHERE id=?', (int(period['log_id']),)).fetchone()
            if descr is None:
                raise ValueError('This log no longer exists')
            for table in ('metricsNumber', 'metricsBoolean'):
                is_boolean = table == 'metricsBoolean'
                summaries = [[0, 0, math.inf, -math.inf] for strip in strips]
                rows = []
                step = [] # the first, lowest, highest and last point of the current step in time
                position = strip_index = last_rowid = 0
                strip_start, strip_end = edges[0], edges[1]
                previous = before = None
                if is_boolean: # was it already on or off when this period started?
                    before = db.execute('SELECT max(date), value FROM metricsBoolean WHERE id=? AND date<? AND value IS NOT NULL', (int(period['log_id']), start)).fetchone()
                    previous = before[1]
                changes = []
                repeats = 0
                for date, value, rowid in db.execute('SELECT date, value, rowid FROM ' + table + ' WHERE id=? AND date>=? AND date<? AND value IS NOT NULL ORDER BY date', (int(period['log_id']), start, end)):
                    while date >= strip_end:
                        strip_index += 1
                        strip_start, strip_end = edges[strip_index], edges[strip_index + 1]
                        position = -1
                    summary = summaries[strip_index]
                    summary[0] += 1
                    summary[1] += value
                    if value < summary[2]:
                        summary[2] = value
                    if value > summary[3]:
                        summary[3] = value
                    if rowid > last_rowid:
                        last_rowid = rowid
                    row = (date, value)
                    if is_boolean: # leave out points where nothing changed, except if they could be an average
                        if value != previous:
                            changes.append(date)
                        else:
                            repeats += 1
                        if value != previous or date % 60000 == 0 or not rows:
                            rows.append(row)
                        previous = value
                        continue
                    new_position = (date - strip_start) * steps // (strip_end - strip_start)
                    if new_position != position or not step:
                        rows += sorted(set(step))
                        step = [row, row, row, row]
                        position = new_position
                    else:
                        if value < step[1][1]:
                            step[1] = row
                        elif value > step[2][1]:
                            step[2] = row
                        step[3] = row
                rows += sorted(set(step))
                if not rows:
                    continue
                if len(rows) > MAX_ROWS: # something that is switched on and off extremely often. Averages are always kept.
                    kept = []
                    for index, row in enumerate(rows):
                        position = (row[0] - start) * steps * amount // (end - start)
                        if index == 0 or position != kept_position:
                            kept_position, kept_amount = position, 0
                        kept_amount += 1
                        if kept_amount <= 3 or 0 < row[1] < 1 or index == len(rows) - 1:
                            kept.append(row)
                    rows = kept

                low, high = min(summary[2] for summary in summaries), max(summary[3] for summary in summaries)
                parts = None
                if is_boolean:
                    low, high = -0.15, 1.15
                    if before[0] is not None:
                        rows.insert(0, before)
                    elif repeats: # this device also stores points if nothing changed, so the first point doesn't have to be a change
                        changes = changes[1:]
                    parts = get_on_off_parts(rows, end)
                else:
                    padding = (high - low) * 0.05 or max(abs(high) * 0.05, 1)
                    low, high = low - padding, high + padding
                settings = {'interval': '', 'sections': period['graphs'], 'orientation': period['orientation'], 'share': False, 'delete': period['delete'], 'title': period['title'], 'unit': period['unit']}
                return {'id': period['log_id'], 'descr': descr[0], 'settings': settings, 'table': table, 'parts': parts, 'changes': changes, 'low': low, 'high': high, 'start': moments[0], 'end': moments[-1],
                        'rows': rows, 'last_rowid': last_rowid, 'strips': strips, 'summaries': dict(zip(strips, summaries)), 'graphs_per_page': period['graphs']}
            return None
        finally:
            db.close()


    def delete_printed_period(self, log):
        """ Deletes the period that the user printed. There can be over a million points, so this is done in small steps, because the gateway can't store new data in the meantime.
            If this is interrupted, then it continues later. """
        if not log['delete'] or self.handler.do_not_delete_after_printing or log['table'] not in ('metricsNumber', 'metricsBoolean'):
            return False
        db = self.open_database()
        try:
            db.execute('PRAGMA secure_delete = ON') # overwrite the data in the file, instead of only marking it as deleted
            if db.execute('SELECT descr FROM metricIds WHERE id=?', (int(log['id']),)).fetchone() != (log['descr'],): # the log was removed. Its number may now belong to another log.
                return False
            where = ' WHERE id=? AND date>=? AND date<? AND rowid<=?'
            parameters = (int(log['id']), round(log['start'] * 1000), round(log['end'] * 1000), log['last_rowid'])
            row_ids = db.execute('SELECT rowid FROM ' + log['table'] + where, parameters).fetchall()
            for index in range(0, len(row_ids), 5000):
                db.executemany('DELETE FROM ' + log['table'] + ' WHERE rowid=? AND id=? AND date>=? AND date<?', [row_id + parameters[:3] for row_id in row_ids[index:index + 5000]])
                db.commit()
                time_module.sleep(0.05)
            return True
        finally:
            db.close()


    def delete_printed(self, job):
        """ Deletes exactly what is on the paper. Points that were added after the print was made are kept. """
        db = self.open_database()
        try:
            db.execute('PRAGMA secure_delete = ON') # overwrite the data in the file, instead of only marking it as deleted
            for log in job['logs']:
                current = self.data['print_logs'].get(log['id'])
                if log['delete'] and not self.handler.do_not_delete_after_printing and current is not None and current['delete']:
                    if log['table'] not in ('metricsNumber', 'metricsBoolean'):
                        continue
                    db.execute('DELETE FROM ' + log['table'] + ' WHERE id=? AND date>=? AND date<? AND rowid<=?',
                               (int(log['id']), round(log['start'] * 1000), round(log['end'] * 1000), log['last_rowid']))
            db.commit()
        finally:
            db.close()


    # SETTINGS

    def save_settings(self, printer, logs, now=None, quiet=None):
        """ Checks and saves the choices the user made. Raises a ValueError if something is wrong with them. """
        now = now or datetime.now()
        if printer not in ('', 'peripage', self.data['printer']) and printer not in ['cups:' + p['name'] for p in get_cups_printers() if not p['raw']]:
            raise ValueError('This printer is not available')
        if quiet is not None:
            quiet = {'enabled': quiet['enabled'] is True, 'start': int(quiet['start']), 'end': int(quiet['end'])}
            if not (0 <= quiet['start'] < 24 and 0 <= quiet['end'] < 24):
                raise ValueError('Invalid quiet hours')
            if quiet['enabled'] and quiet['start'] == quiet['end']:
                raise ValueError('The quiet hours can not start and end at the same time.')
        known = {log['id']: log for log in self.get_logs()}
        with self.lock:
            result = {}
            before = self.get_choices()
            paused = {log_id: log for log_id, log in self.data.get('print_paused', {}).items() if 0 <= now.timestamp() - log['paused'] < UNDO_TIME}
            for log_id, wanted in logs.items():
                if wanted.get('interval', 'none') == 'none':
                    continue
                if log_id not in known:
                    raise ValueError('One of the logs no longer exists')
                settings = self.check_settings(wanted)
                settings['descr'] = known[log_id]['descr']
                old = self.data['print_logs'].get(log_id)
                if old and old['descr'] == settings['descr']:
                    settings.update({key: old[key] for key in ('since', 'armed', 'error', 'retry_at', 'attempts', 'last_print')})
                    settings['chosen'] = old.get('chosen', 0)
                    if old['interval'] != settings['interval']:
                        settings['armed'] = now.timestamp()
                        settings['retry_at'] = 0
                        if not settings['last_print'] and 0 <= now.timestamp() - settings['chosen'] < UNDO_TIME: # still choosing, so the first choice doesn't matter
                            settings['since'] = period_start(now, settings['interval']).timestamp()
                else:
                    settings.update({'since': period_start(now, settings['interval']).timestamp(), 'armed': now.timestamp(), 'error': '', 'retry_at': 0, 'attempts': 0, 'last_print': 0, 'chosen': now.timestamp()})
                    if log_id in paused and paused[log_id]['descr'] == settings['descr']: # it was only just switched off, so continue where it was
                        settings.update({key: paused[log_id][key] for key in ('since', 'last_print', 'chosen')})
                if printer != self.data['printer']:
                    settings.update({'armed': now.timestamp(), 'retry_at': 0, 'attempts': 0, 'error': ''}) # never start printing at the moment that a printer is selected
                result[log_id] = settings
            for log_id, old in self.data['print_logs'].items():
                if log_id not in result:
                    paused[log_id] = {'descr': old['descr'], 'since': old['since'], 'last_print': old['last_print'], 'chosen': old.get('chosen', 0), 'paused': now.timestamp()}
            self.data['print_paused'] = {log_id: log for log_id, log in paused.items() if log_id not in result}
            self.data['printer'] = printer
            self.data['print_logs'] = result
            if quiet is not None:
                self.data['print_quiet'] = quiet
            if self.get_choices() != before:
                self.settled = now.timestamp() + SETTLE_TIME
            return self.handler.save_persistent_data()


    def get_choices(self):
        """ Everything the user can choose that has an effect on scheduled prints """
        logs = {log_id: [settings[key] for key in ('interval', 'delete', 'sections', 'orientation', 'share')] for log_id, settings in self.data['print_logs'].items()}
        return [self.data['printer'], logs, dict(self.data['print_quiet'])]


    def check_settings(self, wanted):
        settings = {
            'interval': str(wanted['interval']),
            'delete': wanted.get('delete', True) is not False,
            'sections': int(wanted.get('sections', 0)), # 0 is automatic
            'orientation': str(wanted.get('orientation', 'auto')),
            'share': wanted.get('share', True) is not False,
            'title': str(wanted.get('title', ''))[:200],
            'unit': str(wanted.get('unit', ''))[:30],
        }
        if settings['interval'] not in INTERVALS or settings['orientation'] not in ('auto', 'landscape', 'portrait') or not 0 <= settings['sections'] <= MAX_SECTIONS:
            raise ValueError('Invalid print settings')
        return settings


    def get_state(self):
        """ Everything the print tab needs to know that can change over time """
        now = datetime.now()
        logs = {}
        for log_id, settings in self.data['print_logs'].items():
            logs[log_id] = dict(settings, next_print=self.get_next_print(settings, now).timestamp())
        return {'printer': self.data['printer'], 'print_logs': logs, 'quiet': self.data['print_quiet'], 'next': self.get_next(now), 'busy': bool(self.busy or self.request or self.data.get('print_job')), 'message': self.message}


    def get_next_print(self, settings, now):
        """ When this log will be printed, if there is something to print by then """
        if period_start(now, settings['interval']).timestamp() > max(settings['since'], settings['armed']): # waiting for the end of the quiet hours, or for another attempt
            moment = datetime.fromtimestamp(max(now.timestamp(), settings['retry_at']))
        else:
            moment = next_period(now, settings['interval'])
        return after_quiet(max(moment, datetime.fromtimestamp(self.settled)), self.data['print_quiet'])


    def is_held(self, settings):
        """ Should this log have been printed during the quiet hours? """
        first = next_period(datetime.fromtimestamp(settings['since']), settings['interval'])
        return is_quiet(first, self.data['print_quiet'])


    def get_next(self, now):
        """ When something will be printed on schedule, and an estimate of how much. It's not known yet if all logs will have data by then. """
        if self.data['printer'] == '' or not self.data['print_logs']:
            return None
        moments = [(self.get_next_print(settings, now), settings) for settings in list(self.data['print_logs'].values())]
        first = min(moment for moment, settings in moments)
        items = []
        for moment, settings in moments:
            start, end = datetime.fromtimestamp(settings['since']), period_start(moment, settings['interval'])
            if moment - first < timedelta(seconds=30) and end > start:
                settings = dict(settings, held=self.is_held(settings))
                items.append({'settings': settings, 'strips': get_print_strips(settings, start, end)})
        return {'time': first.timestamp(), 'logs': len(items), 'pages': len(divide_over_pages(items)), 'graphs': sum(len(item['strips']) for item in items)}


    # PRINTING

    def request_print(self, kind, period=None):
        with self.lock:
            if self.data['printer'] == '':
                return 'Select a printer first.'
            if kind == 'now' and not self.data['print_logs']:
                return 'There are no logs to print. First select how frequently a log should be printed.'
            if self.busy or self.request or self.data.get('print_job'):
                return 'The previous print is not done yet.'
            self.message = ''
            self.period = period
            self.request = kind
            return ''


    def tick(self, now):
        """ Runs every few seconds """
        self.busy = True
        try:
            if self.data.get('print_job'):
                self.follow_up(now)
                return
            if self.data['printer'] == '':
                self.request = None
                return

            request = self.request
            if request == 'test':
                item = make_test_item(now)
                try:
                    self.print_items([item], now, 'test')
                except PrintError as ex:
                    self.message = str(ex)
                finally:
                    self.request = None
                return

            if request == 'period':
                try:
                    item = self.load_period(self.period)
                    if item is None:
                        raise PrintError('There are no measurements in this period.')
                    self.print_items([item], now, 'period')
                except Exception as ex:
                    self.message = (str(ex) if isinstance(ex, PrintError) else 'Error while creating the print: ' + str(ex)) + ' No data was deleted.'
                finally:
                    self.request = None
                return

            due = {}
            for log_id, settings in list(self.data['print_logs'].items()):
                if request == 'now':
                    due[log_id] = now - timedelta(seconds=2) # leave some time for new points to reach the database
                else:
                    moment = period_start(now, settings['interval'])
                    if now.timestamp() >= self.settled and not is_quiet(now, self.data['print_quiet']) and moment.timestamp() > max(settings['since'], settings['armed']) and now.timestamp() >= settings['retry_at']:
                        due[log_id] = moment
                if settings['since'] > now.timestamp() + 60: # the clock was wrong earlier
                    settings['since'] = period_start(now, settings['interval']).timestamp()
                    settings['armed'] = now.timestamp()
                    due.pop(log_id, None)
            if due:
                self.print_logs(due, now)
            elif request == 'now':
                self.message = 'There is nothing new to print.'
            self.request = None
        finally:
            self.busy = False


    def print_logs(self, due, now):
        items = []
        try:
            db = self.open_database()
            try:
                known = dict(db.execute('SELECT id, descr FROM metricIds').fetchall())
                for log_id, end in due.items():
                    with self.lock:
                        settings = self.data['print_logs'].get(log_id)
                        if settings is None:
                            continue
                        if known.get(int(log_id)) != settings['descr']: # the log was removed. Its number may now belong to another log.
                            del self.data['print_logs'][log_id]
                            self.handler.save_persistent_data()
                            continue
                    start = datetime.fromtimestamp(settings['since'])
                    item = self.load_item(db, log_id, dict(settings, held=self.request != 'now' and self.is_held(settings)), start, end) if end > start else None
                    if item:
                        items.append(item)
                    elif end > start: # nothing was measured, so no paper is needed
                        with self.lock:
                            settings['since'] = end.timestamp()
                            settings['error'] = ''
            finally:
                db.close()
            if not items:
                self.message = 'There is nothing new to print.'
                self.handler.save_persistent_data()
                return
            self.print_items(items, now, 'logs')
        except Exception as ex:
            message = str(ex) if isinstance(ex, PrintError) else 'Error while creating the print: ' + str(ex)
            self.print_failed(list(due), message, now)


    def print_items(self, items, now, kind):
        """ Sends the pages to the printer. Raises a PrintError if that fails. """
        job = {'kind': kind, 'started': now.timestamp(), 'printed': False, 'logs': []}
        if kind == 'logs':
            job['logs'] = [{'id': item['id'], 'table': item['table'], 'start': item['start'].timestamp(), 'end': item['end'].timestamp(),
                            'last_rowid': item['last_rowid'], 'delete': item['settings']['delete']} for item in items]
        elif kind == 'period':
            item = items[0]
            job['logs'] = [{'id': item['id'], 'descr': item['descr'], 'table': item['table'], 'start': item['start'].timestamp(), 'end': item['end'].timestamp(),
                            'last_rowid': item['last_rowid'], 'delete': item['settings']['delete']}]
        printer = self.data['printer']
        if printer == 'peripage':
            self.print_on_peripage(items)
            job['printed'] = True
        else:
            name = printer[len('cups:'):]
            details = [p for p in get_cups_printers() if p['name'] == name]
            if not details:
                raise PrintError('The printer was not found. Is it turned on?')
            if details[0]['raw']:
                raise PrintError('This printer queue has no driver, so it can not print these pages.')
            paper = get_paper_size(name)
            pages = divide_over_pages(items)
            pdf = make_pdf((draw_page(page, i + 1, len(pages), paper, 600, now) for i, page in enumerate(pages)), paper)
            job['cups_job'] = submit_cups_job(name, pdf, paper)
        with self.lock:
            self.data['print_job'] = job # remembered, so that a restart of the controller doesn't cause a second print
            self.handler.save_persistent_data()
        if job['printed']:
            self.follow_up(now)


    def print_on_peripage(self, items):
        handler = self.handler
        with handler.printer_lock:
            if not handler.connect_to_printer():
                raise PrintError('Could not connect to the Bluetooth printer. Is it turned on?')
            handler.busy_connecting_to_printer = True # stops the clock thread from talking to the printer
            try:
                handler.printer.setConcentration({'low': 0, 'medium': 1}.get(handler.persistent_data['printer_contrast'], 2))
                for item in items:
                    handler.printer.printImage(draw_roll(item))
                    handler.printer.printBreak(100)
            except Exception as ex:
                raise PrintError('The Bluetooth printer stopped responding: ' + str(ex))
            finally:
                handler.printer_connection_counter = 0
                handler.busy_connecting_to_printer = False


    def follow_up(self, now):
        """ Checks if the print is done, and only then deletes the data """
        job = self.data['print_job']
        if not job['printed']:
            try:
                verdict = judge_cups_job(get_cups_job(job['cups_job']))
            except Exception as ex:
                print("Could not ask CUPS about the print job: " + str(ex))
                verdict = 'busy'
            if verdict == 'busy':
                if 0 <= now.timestamp() - job['started'] < JOB_TIMEOUT:
                    return
                verdict = 'The printer did not finish in time. Is it turned on, and does it have paper?'
            forget_cups_job(job['cups_job'])
            if verdict != 'printed':
                with self.lock:
                    self.data['print_job'] = None
                self.print_failed([log['id'] for log in job['logs']] if job['kind'] == 'logs' else [], verdict + (' No data was deleted.' if job['kind'] == 'period' else ''), now)
                return
            with self.lock:
                job['printed'] = True
                self.handler.save_persistent_data()

        erased = False
        if job['kind'] == 'period': # this doesn't change what will be printed on schedule
            erased = self.delete_printed_period(job['logs'][0])
            job['logs'] = []
        elif job['logs']:
            self.delete_printed(job) # if this raises an error, for example because the database is busy, then it's tried again in a few seconds
        with self.lock:
            for log in job['logs']:
                settings = self.data['print_logs'].get(log['id'])
                if settings is not None:
                    settings.update({'since': max(settings['since'], log['end']), 'last_print': now.timestamp(), 'error': '', 'retry_at': 0, 'attempts': 0})
            self.data['print_job'] = None
            self.message = 'The test page was printed.' if job['kind'] == 'test' else 'The print is done, and the printed data was erased.' if erased else 'The print is done.'
            self.handler.save_persistent_data()


    def print_failed(self, log_ids, message, now):
        print("Printing failed, no log data was deleted")
        with self.lock:
            self.message = message + (' No data was deleted.' if log_ids else '')
            for log_id in log_ids:
                settings = self.data['print_logs'].get(log_id)
                if settings is not None:
                    settings['error'] = message
                    settings['attempts'] += 1
                    retry_at = next_period(now, settings['interval']).timestamp()
                    if settings['attempts'] <= MAX_RETRIES:
                        retry_at = min(retry_at, now.timestamp() + 3600)
                    settings['retry_at'] = retry_at
            self.handler.save_persistent_data()


    def preview(self, printer, logs):
        """ Shows what a scheduled print looks like, using the last complete period of each log. Doesn't print or delete anything. """
        now = datetime.now()
        items = []
        empty = []
        db = self.open_database()
        try:
            for log_id, wanted in logs.items():
                if wanted.get('interval', 'none') == 'none':
                    continue
                settings = self.check_settings(wanted)
                end = period_start(now, settings['interval'])
                start = period_start(end - timedelta(seconds=1), settings['interval'])
                item = self.load_item(db, log_id, settings, start, end)
                if item:
                    items.append(item)
                else:
                    empty.append(settings['title'])
        finally:
            db.close()
        return dict(self.draw_preview(printer, items, now), empty=empty)


    def preview_period(self, wanted):
        """ Shows what printing a period of a single log looks like """
        item = self.load_period(self.check_period(wanted))
        if item is None:
            raise ValueError('There are no measurements in this period.')
        return dict(self.draw_preview(self.data['printer'], [item], datetime.now()), points=sum(summary[0] for summary in item['summaries'].values()))


    def draw_preview(self, printer, items, now):
        if printer == 'peripage':
            total = len(items)
            images = [draw_roll(item) for item in items[:4]]
        else:
            pages = divide_over_pages(items)
            total = len(pages)
            images = []
            for index, page in enumerate(pages[:4]):
                image = draw_page(page, index + 1, total, 'A4', 300, now)
                if page[0] == 'landscape':
                    image = image.transpose(Image.Transpose.ROTATE_270)
                images.append(image.convert('L').resize((image.width // 2, image.height // 2), Image.Resampling.BOX))
        result = []
        for image in images:
            buffer = io.BytesIO()
            image.save(buffer, 'PNG')
            result.append(base64.b64encode(buffer.getvalue()).decode())
        return {'images': result, 'total': total}



def make_test_item(now):
    """ A made-up log, to test a printer without using real data """
    end = period_start(now, '1d')
    start = end - timedelta(days=1)
    rows = [(round((start.timestamp() + i * 300) * 1000), 20 + 4 * math.sin(i / 46) + math.sin(i / 5) / 2) for i in range(288)]
    settings = {'interval': '1d', 'delete': False, 'sections': 4, 'orientation': 'landscape', 'share': True, 'title': 'Test page with made-up data', 'unit': ''}
    return {'id': '', 'settings': settings, 'table': 'metricsNumber', 'low': 14, 'high': 26, 'start': start, 'end': end, 'rows': rows, 'last_rowid': 0,
            'strips': make_strips(start, end, '1d', 4)}
