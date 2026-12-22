"""Privacy Manager API handler."""


import os
import re
import sys
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lib'))
import json
import ppa6
#import time
import time as time_module
#from time import sleep
#from datetime import datetime, timedelta
import sqlite3
import requests
import threading
#import datetime
from datetime import time,date,datetime,timedelta,timezone
#from datetime import date
import functools
import subprocess
#import matplotlib.pyplot as plt

try:
    from PIL import Image
except:
    print("Error: could not load Pillow library. Printing will not be possible.")

try:
    from gateway_addon import Database, APIHandler, APIResponse
    #print("succesfully loaded APIHandler and APIResponse from gateway_addon")
except:
    print("Could not load vital libraries to interact with the controller, exiting.")
    sys.exit(1)
    
from .privacy_manager_adapter import *
from .log_printer import LogPrinter, get_cups_printers, mark_duplicate_printers, INTERVALS, AUTO_SECTIONS, ROWS_PER_PAGE
from .log_pruner import LogPruner

print = functools.partial(print, flush=True)



_TIMEOUT = 3

# How much of a log the sculptor shows at once
SCULPTOR_STEPS = 600
MAX_SCULPTOR_POINTS = 1500

_CONFIG_PATHS = [
    os.path.join(os.path.expanduser('~'), '.webthings', 'config'),
]

if 'WEBTHINGS_HOME' in os.environ:
    _CONFIG_PATHS.insert(0, os.path.join(os.environ['WEBTHINGS_HOME'], 'config'))



class PrivacyManagerAPIHandler(APIHandler):
    """Power settings API handler."""

    def __init__(self, verbose=False):
        """Initialize the object."""
        #print("INSIDE API HANDLER INIT")

        self.addon_name = 'privacy-manager'
        self.server = 'http://127.0.0.1:8080'
        self.DEV = False
        self.DEBUG = False
        
        self.adapter = None    
        self.running = True
        self.save_lock = threading.Lock()
        
        self.things = [] # Holds all the things, updated via the API. Used to display a nicer thing name instead of the technical internal ID.
        self.data_types_lookup_table = {}
        self.duration_lookup_table = {'1':'1 minute',
                                    '10':'10 minutes',
                                    '20':'20 minutes',
                                    '30':'30 minutes',
                                    '60':'1 hour',
                                    '120':'2 hours',
                                    '240':'4 hours',
                                    '480':'8 hours',
                                }
                                
        # printer
        self.doing_bluetooth_scan = False
        self.printer = None
        self.busy_connecting_to_printer = False
        self.printer_connected = False
        self.printer_connection_counter = 0
        self.printer_contrast = 1
        self.printer_lock = threading.RLock() # only one thing can be printed at a time
        self.do_not_delete_after_printing = False # only used during development
        self.power_timeout_set = False
        self.last_printer_check_time = 0
        self.printer_disconnected_counter = 0
        self.printer_disconnected_retry_delay = 30 # can be as low as 30 seconds initially, then slowly grows to about 10 minutes between reconnect attempts
        
        
        
        try:
            manifest_fname = os.path.join(
                os.path.dirname(__file__),
                '..',
                'manifest.json'
            )

            with open(manifest_fname, 'rt') as f:
                manifest = json.load(f)

            APIHandler.__init__(self, manifest['id'])
            self.manager_proxy.add_api_handler(self)
            

            # LOAD CONFIG
            try:
                self.add_from_config()
            except Exception as ex:
                print("Error loading config: " + str(ex))

            
            if self.DEBUG:
                print("self.manager_proxy = " + str(self.manager_proxy))
                print("Created new API HANDLER: " + str(manifest['id']))
        except Exception as e:
            print("Failed to init UX extension API handler: " + str(e))
        
        try:
            #self.addon_path = os.path.join(os.path.expanduser('~'), '.webthings', 'addons', 'privacy-manager')
            self.addon_path =  os.path.join(self.user_profile['addonsDir'], self.addon_name)
            self.log_dir_path = os.path.join(self.user_profile['baseDir'], 'log')
            self.log_db_path = os.path.join(self.log_dir_path, 'logs.sqlite3')
            self.persistence_file_path = os.path.join(self.user_profile['dataDir'], self.addon_name, 'persistence.json')
            
            self.external_picture_drop_dir = os.path.join(self.user_profile['dataDir'], self.addon_name, 'printme')
            
            
        except Exception as e:
            print("Failed to further init UX extension API handler: " + str(e))
            
        # Respond to gateway version
        try:
            if self.DEBUG:
                print(self.gateway_version)
        except:
            print("self.gateway_version did not exist")
        
        
        self.persistent_data = {'printer_mac':'', 'printer_name':'','internal_logs_auto_delete':True}
        
        should_save_persistent_data = False
        # Get persistent data
        try:
            with open(self.persistence_file_path) as f:
                self.persistent_data = json.load(f)
                
                if self.DEBUG:
                    print("Persistence data was loaded succesfully.")
                    
                

        except:
            print("Could not load persistent data (if you just installed the add-on then this is normal)")
            self.persistent_data = {'printer_mac':'', 'printer_name':'','internal_logs_auto_delete':True}
            should_save_persistent_data = True
        
        if 'printer_mac' not in self.persistent_data:
            if self.DEBUG:
                print("printer_mac was not in persistent data, adding it now.")
            self.persistent_data['printer_mac'] = ''
            self.persistent_data['printer_name'] = ''
            should_save_persistent_data = True

        if 'internal_logs_auto_delete' not in self.persistent_data:
            self.persistent_data['internal_logs_auto_delete'] = True
            should_save_persistent_data = True
        
        if 'duration' not in self.persistent_data:
            self.persistent_data['duration'] = 30
            should_save_persistent_data = True
        
        if 'printer_contrast' not in self.persistent_data:
            self.persistent_data['printer_contrast'] = 'medium'
            should_save_persistent_data = True
        
        if should_save_persistent_data:
            self.save_persistent_data()
        
        self.log_printer = LogPrinter(self)
        self.log_pruner = LogPruner(self)
        
        self.get_logs_list()
        
        self.connect_to_printer()
        
        
        
        try:
            self.adapter = PrivacyManagerAdapter(self,verbose=False)
            #self.manager_proxy.add_api_handler(self.extension)
            if self.DEBUG:
                print("ADAPTER created")
        except Exception as ex:
            print("Failed to start ADAPTER. Error: " + str(ex))
        
        self.running = True
        
        try:
            if self.DEBUG:
                print("Starting the privacy manager clock thread")
            t = threading.Thread(target=self.clock)
            t.daemon = True
            t.start()
        except Exception as ex:
            print("Error starting the clock thread: " + str(ex))
        
        self.log_printer.start()
        

        if self.DEBUG:
            print("Privacy manager init complete")
        
        
        #while(self.running):
        #    time_module.sleep(1)
        

    def clock(self):
        """ Runs continuously. Cleans up internal logs, and keeps the connection to the Bluetooth printer alive """
        if self.DEBUG:
            print("clock thread init")
        time_module.sleep(5)
        #last_run = 0
        previous_check = datetime.now()
        #previous_printer_battery_check_time = 0
        #self.printer_connection_counter = 0
        
        while self.running:
            #last_run = time_module.time()
            try:
                current_datetime = datetime.now()
                last_check = previous_check
                previous_check = current_datetime
                
                # If internal logs should be auto-deleted, it will be attempted once per hour, at three minutes past the hour.
                if self.persistent_data['internal_logs_auto_delete'] == True and self.DEBUG == False:
                    if moment_has_passed( current_datetime.replace(minute=3, second=0, microsecond=0), last_check, current_datetime):
                        self.internal_logs("delete", "all")
            
            except Exception as ex:
                print("error in clock thread: " + str(ex))
            
            #print("clock zzz")
            time_module.sleep(1)
            
            # Keep bluetooth connection to printer alive
            if not self.busy_connecting_to_printer:
                try:
                    if self.printer != None:
                        if self.printer_connected:
                            self.printer_connection_counter += 1
                            self.printer_disconnected_retry_delay = 30
                            #if timestamp - previous_printer_battery_check_time > 30:
                            if self.printer_connection_counter > 28:
                                if self.DEBUG:
                                    print("requesting battery level from printer to keep it awake")
                                self.printer_connection_counter = 0
                                self.printer_battery_level = self.printer.getDeviceBattery()
                                if self.DEBUG:
                                    print("self.printer_battery_level: " + str(self.printer_battery_level))
                                try:
                                    if 'printer_battery' in self.adapter.thing.properties:
                                        self.adapter.thing.properties['printer_battery'].update(int(self.printer_battery_level))
                                except Exception as ex:
                                    print("error updating battery level on thing: " + str(ex))
                        else:
                            self.printer_disconnected_counter += 1
                            if self.printer_disconnected_counter > self.printer_disconnected_retry_delay:
                                self.printer_disconnected_counter = 0
                                if self.DEBUG:
                                    print("Clock: will try to reconnected to printer. self.printer_disconnected_retry_delay: " + str(self.printer_disconnected_retry_delay))
                                if self.print_test():
                                    if self.DEBUG:
                                        print("Clock: succesfully reconnected to printer")
                                else:
                                    if self.printer_disconnected_retry_delay < 360:
                                        self.printer_disconnected_retry_delay += 60
                                    elif self.printer_disconnected_retry_delay < 3600:
                                        self.printer_disconnected_retry_delay += 180
                                    if self.DEBUG:
                                        print("Clock: could not reconnect to printer")
                            
                            
                        #if self.DEBUG:
                        #    print(f'Printer battery level: {self.printer_battery_level}%')
                except Exception as ex:
                    if self.DEBUG:
                        print("Error with periodic connnection upkeep to printer: " + str(ex))
                    #self.printer_connected = False

                    
            # print any picture that appears
            try:
                if self.printer != None:
                    if self.persistent_data['printer_mac'] != '':
                        
                        with os.scandir(self.external_picture_drop_dir) as files:
                            for item in files:
                                if item.is_file():
                                    filename = os.path.join(self.external_picture_drop_dir, str(item.name))
                                    if self.DEBUG:
                                        print(" picture(s) spotted in the external drop-off location: " + str(filename))
                                    self.print_image_file(filename)
                                    time_module.sleep(10)
                                    break
                            
                        
            except Exception as ex:
                if self.DEBUG:
                    print("Error with periodic connnection upkeep to printer: " + str(ex))
            


    # Read the settings from the add-on settings page
    def add_from_config(self):
        """Attempt to read config data."""
        try:
            database = Database('privacy-manager')
            if not database.open():
                print("Could not open settings database")
                return
            
            config = database.load_config()
            database.close()
            
        except:
            print("Error! Failed to open settings database.")
            exit()
        
        if not config:
            print("Error loading config from database")
            return
        
        if self.DEV:
            print(str(config))
            
        if 'Do not delete after printing' in config:
            self.do_not_delete_after_printing = bool(config['Do not delete after printing'])
            if self.DEBUG:
                print("-Do not delete after printing preference was in config: " + str(self.do_not_delete_after_printing))
            
        if 'Debugging' in config:
            self.DEBUG = bool(config['Debugging'])
            if self.DEBUG:
                print("-Debugging preference was in config: " + str(self.DEBUG))



    def handle_request(self, request):
        """
        Handle a new API request for this handler.

        request -- APIRequest object
        """
        
        try:
        
            if request.method != 'POST':
                print("warning, Privacy Manager API received a GET request")
                return APIResponse(status=404)
            
            if request.path == '/ajax' or request.path == '/get_property_data' or request.path == '/point_change_value' or request.path == '/point_delete' or request.path == '/prune' or request.path == '/internal_logs' or request.path == '/init' or request.path == '/sculptor_init' or request.path == '/printer_scan' or request.path == '/print_init' or request.path == '/print_state' or request.path == '/print_settings' or request.path == '/print_preview' or request.path == '/print_now' or request.path == '/print_period' or request.path == '/print_period_preview' or request.path == '/print_test_page' or request.path == '/print_test' or request.path == '/forget_printer' or request.path == '/print_image':

                try:
                    if request.path == '/ajax':
    
                        state = "ok"
                        
                        try:
                            action = str(request.body['action']) 
                        except:
                            print("No specific action provided.")
                        
                        
                        if action == 'quick_delete':
                            if self.DEBUG:
                                print("in quick delete")
                            self.persistent_data['duration'] = int(request.body['duration'])
                            self.save_persistent_data()
                            if not self.quick_delete_filter(self.persistent_data['duration']):
                                state = "error"
                            
                            # set duration on thing too. The thing uses names, such as "1 hour".
                            duration_name = self.duration_lookup_table.get(str(self.persistent_data['duration']))
                            if duration_name != None:
                                self.adapter.thing.properties["data_deletion_duration"].update(duration_name)
                            
                            return APIResponse(
                              status=200,
                              content_type='application/json',
                              content=json.dumps({'state' : state}),
                            )
                        
                        
                    
                    
                    
                    
                    if request.path == '/init' or request.path == '/sculptor_init':
                        #print("handling API request to /init or /sculptor_init")
                        # Get the list of properties that are being logged
                        try:
                            logs_list = self.get_logs_list()
                            #print(str(logs_list))
                            if isinstance(logs_list, str):
                                state = 'error'
                            else:
                                state = 'ok'
                                
                            #internal_logs_auto_delete = False
                            try:
                                internal_logs_auto_delete = bool(self.persistent_data['internal_logs_auto_delete'])
                            except Exception as ex:
                                print("internal_logs_auto_delete init error: " + str(ex))
                                self.persistent_data['internal_logs_auto_delete'] = True
                                self.save_persistent_data()
                            
                            return APIResponse(
                              status=200,
                              content_type='application/json',
                              content=json.dumps({'state': state, 
                                                  'logs': logs_list, 
                                                  'scanning': self.doing_bluetooth_scan, 
                                                  'persistent': self.persistent_data, 
                                                  'printer_connected':self.printer_connected, 
                                                  'internal_logs_auto_delete': self.persistent_data['internal_logs_auto_delete'], 
                                                  'debug': self.DEBUG}),
                            )
                        except Exception as ex:
                            print("Error handling init request: " + str(ex))
                            return APIResponse(
                              status=500,
                              content_type='application/json',
                              content=json.dumps({"state":"error",
                                                  "message":"Error while getting initialisation data: " + str(ex)}),
                            )
                            
                    
                    
                    
                    elif request.path == '/printer_scan':
                        try:
                            found = None # another scan is still busy
                            if self.doing_bluetooth_scan == False:
                                if self.DEBUG:
                                    print("starting bluetooth HCI scan")
                                self.doing_bluetooth_scan = True
                                found = self.scan_bluetooth()
                                
                            return APIResponse(
                              status=200,
                              content_type='application/json',
                              content=json.dumps({'state' : 'ok', 'found': found, 'scanning': self.doing_bluetooth_scan, 'persistent': self.persistent_data}),
                            )
                        except Exception as ex:
                            print("Error handling /printer_scan: " + str(ex))
                            return APIResponse(
                              status=500,
                              content_type='application/json',
                              content=json.dumps({'state': 'error', 
                                                  'message':'Error while performing bluetooth printer scan: ' + str(ex)}),
                            )
                            
                    
                    
                    elif request.path in ('/print_init', '/print_state', '/print_settings', '/print_preview', '/print_now', '/print_period', '/print_period_preview', '/print_test_page'):
                        try:
                            result = {'state': 'ok'}
                            
                            if request.path == '/print_init':
                                result['logs'] = self.log_printer.get_logs()
                                result['printers'] = get_cups_printers()
                                mark_duplicate_printers(result['printers'])
                                result['auto_sections'] = AUTO_SECTIONS
                                result['rows_per_page'] = ROWS_PER_PAGE
                                result['intervals'] = INTERVALS
                                result['scanning'] = self.doing_bluetooth_scan
                                result['persistent'] = self.persistent_data
                                result['printer_connected'] = self.printer_connected
                            
                            elif request.path == '/print_settings':
                                if not self.log_printer.save_settings(str(request.body['printer']), dict(request.body['logs']), quiet=request.body.get('quiet')):
                                    result = {'state': 'error', 'message': 'The settings could not be saved'}
                            
                            elif request.path == '/print_preview':
                                result.update(self.log_printer.preview(str(request.body['printer']), dict(request.body['logs'])))
                            
                            elif request.path == '/print_period_preview':
                                result.update(self.log_printer.preview_period(dict(request.body)))
                            
                            elif request.path == '/print_period':
                                problem = self.log_printer.request_print('period', self.log_printer.check_period(dict(request.body)))
                                if problem:
                                    result = {'state': 'error', 'message': problem}
                            
                            elif request.path == '/print_now' or request.path == '/print_test_page':
                                problem = self.log_printer.request_print('now' if request.path == '/print_now' else 'test')
                                if problem:
                                    result = {'state': 'error', 'message': problem}
                            
                            result['print'] = self.log_printer.get_state()
                            return APIResponse(
                              status=200,
                              content_type='application/json',
                              content=json.dumps(result),
                            )
                        except Exception as ex:
                            print("Error in " + str(request.path) + ": " + str(ex))
                            return APIResponse(
                              status=200,
                              content_type='application/json',
                              content=json.dumps({'state': 'error', 'message': str(ex)}),
                            )
                    
                    
                    elif request.path == '/print_test':
                        try:
                            if self.DEBUG:
                                print("REQUEST TO TEST PRINTER")
                            printer_connected = self.print_test()
                            
                            return APIResponse(
                              status=200,
                              content_type='application/json',
                              content=json.dumps({'state' : 'ok', 
                                                  'printer_connected': printer_connected, 
                                                  'scanning': self.doing_bluetooth_scan, 
                                                  'persistent': self.persistent_data
                                              }),
                            )
                        except Exception as ex:
                            print("Error in /print_now: " + str(ex))
                            return APIResponse(
                              status=500,
                              content_type='application/json',
                              content=json.dumps({'state': 'error', 'message':'Error while doing test print: ' + str(ex)}),
                            )
                    
                    
                    elif request.path == '/forget_printer':
                        try:
                            if self.DEBUG:
                                print("REQUEST TO FORGET PRINTER")
                            
                            self.persistent_data['printer_mac'] = ""
                            self.persistent_data['printer_name'] = ""
                            if self.persistent_data['printer'] == 'peripage':
                                self.persistent_data['printer'] = ""
                            self.save_persistent_data()
                            self.release_printer()
                            
                            return APIResponse(
                              status=200,
                              content_type='application/json',
                              content=json.dumps({'state' : 'ok'}),
                            )
                        except Exception as ex:
                            print("Error in /print_now: " + str(ex))
                            return APIResponse(
                              status=500,
                              content_type='application/json',
                              content=json.dumps({'state': 'error', 
                                                  'message':'Error while trying to forget printer printer: ' + str(ex)}),
                            )
                    
                    
                    
                    elif request.path == '/print_image':
                        try:
                            state = 'ok'
                            if self.DEBUG:
                                print("REQUEST TO PRINT ICON")
                            
                            if 'filename' in request.body:
                                filename = request.body['filename']
                                icon_path =  os.path.join(self.addon_path, 'images', filename)
                                if os.path.isfile(icon_path) and os.path.isdir(self.external_picture_drop_dir):
                                    destination_path =  os.path.join(self.external_picture_drop_dir, filename)
                                    copy_command = 'cp ' + str(icon_path) + ' ' + destination_path
                                    if self.DEBUG:
                                        print("copying icon to drop-off dir. Copy command: " + str(copy_command))
                                    os.system(copy_command)
                                else:
                                    state = 'error'
                            else:
                                state = 'error'
                            
                            return APIResponse(
                              status=200,
                              content_type='application/json',
                              content=json.dumps({'state' : state}),
                            )
                        except Exception as ex:
                            print("Error in /print_now: " + str(ex))
                            return APIResponse(
                              status=500,
                              content_type='application/json',
                              content=json.dumps({'state': 'error', 
                                                  'message':'Error while doing test print: ' + str(ex)}),
                            )
                    
                    
                    
                    
                    
                    elif request.path == '/get_property_data':
                        try:
                            if self.DEBUG:
                                print("request.body['property_id'] = " + str(request.body['property_id']))
                            if int(request.body['property_id']) in self.data_types_lookup_table:
                                target_data_type = self.data_types_lookup_table[int(request.body['property_id'])]
                                if self.DEBUG:
                                    print("target data type from internal lookup table: " + str(target_data_type))
                                data = self.get_property_data( str(request.body['property_id']), str(target_data_type), request.body.get('start'), request.body.get('end') )
                                if isinstance(data, str):
                                    state = 'error'
                                else:
                                    state = 'ok'
                            
                                return APIResponse(
                                  status=200,
                                  content_type='application/json',
                                  content=json.dumps({'state' : state, 'data' : data}),
                                )
                            else:
                                print("Warning: /get_property_data log id not in lookup table: " + str(self.data_types_lookup_table))
                                return APIResponse(
                                  status=200,
                                  content_type='application/json',
                                  content=json.dumps({'state' : 'ok', 
                                                      'data' : {'total':0, 'points':[]}}),
                                )
                            
                                    
                            
                        except Exception as ex:
                            print("Error getting log data for log id: " + str(ex))
                            print("Perhaps it wasn't in the lookup table?: " + str(self.data_types_lookup_table))
                            return APIResponse(
                              status=500,
                              content_type='application/json',
                              content=json.dumps("Error while getting thing data: " + str(ex)),
                            )
                            
                            
                    elif request.path == '/point_change_value':
                        try:
                            if self.log_pruner.busy == 'prune':
                                raise Exception("pruning is busy")
                            data = []
                            target_data_type = self.data_types_lookup_table[int(request.body['property_id'])]
                            if self.DEBUG:
                                print("target data type from internal lookup table: " + str(target_data_type))
                            # action, data_type, property_id, new_value, old_date, new_date
                            data = self.point_change_value( str(request.body['action']), target_data_type, str(request.body['property_id']), str(request.body['new_value']), str(request.body['old_date']), str(request.body['new_date']) )
                            if isinstance(data, str):
                                state = 'error'
                            else:
                                state = 'ok'
                            
                            return APIResponse(
                              status=200,
                              content_type='application/json',
                              content=json.dumps({'state' : state, 'data' : data}),
                            )
                        except Exception as ex:
                            if self.DEBUG:
                                print("Error getting thing data: " + str(ex))
                            return APIResponse(
                              status=500,
                              content_type='application/json',
                              content=json.dumps("Error while changing point: " + str(ex)),
                            )
                            
                            
                            
                            
                    elif request.path == '/point_delete':
                        if self.DEBUG:
                            print("POINT DELETE CALLED. request.body: ", request.body)
                        try:
                            if self.log_pruner.busy == 'prune':
                                raise Exception("pruning is busy")
                            data = []
                            
                            action = request.body['action']
                            
                            
                            target_data_type = self.data_types_lookup_table[int(request.body['property_id'])]
                            if self.DEBUG:
                                print("target data type from internal lookup table: " + str(target_data_type))
                            
                            if action.endswith('above') or action.endswith('below'):
                                value = request.body['value']
                                data = self.point_delete(str(request.body['property_id']), target_data_type, "", "", str(action), value ) #new_value,date,property_id
                            else:
                                data = self.point_delete(str(request.body['property_id']), target_data_type, str(request.body['start_date']), str(request.body['end_date']), str(action), None ) #new_value,date,property_id
                            
                            # Check if an error string was returned, or an updated array or data points
                            if isinstance(data, str):
                                state = 'error'
                            else:
                                state = 'ok'
                            
                            if self.DEBUG:
                                print("point delete succes state?: " + str(state))
                            return APIResponse(
                              status=200,
                              content_type='application/json',
                              content=json.dumps({'state' : state, 'data' : data}),
                            )
                        except Exception as ex:
                            print("API: Error deleting point(s): " + str(ex))
                            return APIResponse(
                              status=500,
                              content_type='application/json',
                              content=json.dumps("Error while deleting point(s): " + str(ex)),
                            )
                            
                            
                        
                        
                    # Pruning happens in the background. The page keeps asking for the state until it's done.
                    elif request.path == '/prune':
                        problem = ''
                        action = str(request.body.get('action', 'state'))
                        if action == 'check':
                            problem = self.log_pruner.start('check')
                        elif action == 'prune':
                            problem = self.log_pruner.start('prune', [int(log_id) for log_id in request.body['log_ids']])
                        return APIResponse(
                          status=200,
                          content_type='application/json',
                          content=json.dumps({'state': 'error' if problem else 'ok', 'message': problem, 'prune': self.log_pruner.get_state()}),
                        )
                        
                        
                    elif request.path == '/internal_logs':
                        if self.DEBUG:
                            print("/INTERNAL_LOGS CALLED")
                        try:
                            data = []
                            state = "ok"
                            action = "get"
                            filename = "all"
                            
                            try:
                                action = str(request.body['action']) 
                            except:
                                print("Warning, no specific action provided.")
                                
                            try:
                                filename = str(request.body['filename']) 
                            except:
                                if self.DEBUG:
                                    print("Internal logs API: no specific filename provided")
                                
                            if action == "auto-delete":
                                internal_logs_auto_delete = bool(request.body['internal_logs_auto_delete'])
                                self.persistent_data['internal_logs_auto_delete'] = internal_logs_auto_delete
                                self.save_persistent_data()
                                if internal_logs_auto_delete:
                                    action = "delete" # immediately delete all internal logs
                                
                            # getting list of internal logs, deleting a single internal log, deleting all internal logs

                        
                            data = self.internal_logs(action, filename)
                            if isinstance(data, str):
                                state = 'error'
                            else:
                                state = 'ok'
                                
                            
                            return APIResponse(
                              status=200,
                              content_type='application/json',
                              content=json.dumps({'state' : state, 'data' : data}),
                            )
                        except Exception as ex:
                            print("Error deleting point(s): " + str(ex))
                            return APIResponse(
                              status=500,
                              content_type='application/json',
                              content=json.dumps("Error while getting logs data: " + str(ex)),
                            )
                        
                        
                    else:
                        return APIResponse(
                          status=500,
                          content_type='application/json',
                          content=json.dumps("API error"),
                        )
                        
                        
                except Exception as ex:
                    print("general error handling API request: " + str(ex))
                    return APIResponse(
                      status=500,
                      content_type='application/json',
                      content=json.dumps({'state':"Error"}),
                    )
                    
            else:
                return APIResponse(status=404)
                
        except Exception as e:
            print("Failed to handle UX extension API request: " + str(e))
            return APIResponse(
              status=500,
              content_type='application/json',
              content=json.dumps("API Error"),
            )
        



    # INIT
    def get_logs_list(self): # for data sculptor
        if self.DEBUG:
            print("Getting the logs list and updating lookup table")
        
        try:
            db = sqlite3.connect(self.log_db_path)
        except Exception as e:
            print("Error opening log file: " + str(e))
            return "Error opening log file: " + str(e)
            
        # Get list of properties that are being logged from database
        try:
            result = []
            cursor = db.cursor()
            
            # Find out which kind of data each log has. This only goes through each table once, since there can be millions of points.
            data_types = {}
            for table in ('metricsBoolean', 'metricsNumber'): # if a log has both, then it's treated as a number
                for row in cursor.execute("SELECT DISTINCT id FROM " + table):
                    data_types[row[0]] = table
            
            cursor.execute("SELECT id,descr,maxAge FROM metricIds")
            for row in cursor.fetchall():
                data_type = data_types.get(row[0], "none") # an empty log has no data type. TODO: support for "other" can be added later, if necessary
                if data_type != "none":
                    self.data_types_lookup_table[row[0]] = data_type
                result.append( {'id':row[0],'name':row[1], 'data_type':data_type} )
                
            db.close()
            if self.DEBUG:
                print("logs list: " + str(result))
                print("self.data_types_lookup_table = " + str(self.data_types_lookup_table))
            return result
    
        except Exception as e:
            if self.DEBUG:
                print("Init: Error reading data: " + str(e))
            try:
                db.close()
            except:
                pass
            return "Init: general error reading data: " + str(e)



    # GET DATA FOR A SINGLE LOG
    # A log can have over a million points, which is more than a browser can draw. If there are too many, then the time is divided into small steps,
    # and only the lowest and highest point of each step is returned. These are real points, so they can be changed and deleted.
    def get_property_data(self, property_id, data_type, start=None, end=None):
        if self.DEBUG:
            print("Getting data for single log: " + str(property_id) + ", of type: " + str(data_type))
        
        if not data_type in ("metricsBoolean", "metricsNumber", "metricsOther"):
            return "data_type not of allowed type"
        
        db = None
        try:
            db = sqlite3.connect(self.log_db_path)
            where = " FROM " + data_type + " WHERE id=? AND value IS NOT NULL"
            parameters = [int(property_id)]
            if start is not None and end is not None:
                where += " AND date>=? AND date<=?"
                parameters += [int(start), int(end)]
            
            total, first, last, low, high = db.execute("SELECT count(*), min(date), max(date), min(value), max(value)" + where, parameters).fetchone()
            result = {'total':total, 'first':first, 'last':last, 'low':low, 'high':high}
            
            if total <= MAX_SCULPTOR_POINTS:
                rows = db.execute("SELECT date, value" + where + " ORDER BY date", parameters).fetchall()
            else:
                step = max(1, (last - first + 1) / SCULPTOR_STEPS)
                lowest = [None] * SCULPTOR_STEPS
                highest = [None] * SCULPTOR_STEPS
                edges = {} # the first and last point are always shown
                for row in db.execute("SELECT date, value" + where, parameters):
                    date, value = row
                    position = min(int((date - first) / step), SCULPTOR_STEPS - 1) # a new point could have been added just now
                    current = lowest[position]
                    if current is None:
                        lowest[position] = highest[position] = row
                    elif value < current[1]:
                        lowest[position] = row
                    elif value > highest[position][1]:
                        highest[position] = row
                    if date == first or date == last:
                        edges[date] = row
                rows = sorted(set(row for row in lowest + highest + list(edges.values()) if row is not None))
            
            result['points'] = [{'date':row[0], 'value':row[1]} for row in rows]
            return result
    
        except Exception as e:
            print("Get property data: error reading data: " + str(e))
            return "get_property_data: error reading data: " + str(e)
        finally:
            if db is not None:
                db.close()
        
        
        
        
    # CHANGE VALUE OF A SINGLE POINT
    def point_change_value(self, action, data_type, property_id, new_value, old_date, new_date):
        #if self.DEBUG:
        #    print("Asked to change/create data point for property " + str(property_id) + " of type " + str(data_type) + " in table " + str(action) + " to " + str(new_value))
        result = "error"
        
        if property_id == None or action == None:
            if self.DEBUG:
                print("No action set or property ID provided")
            return "error"
        
        if not data_type in ("metricsBoolean", "metricsNumber", "metricsOther"):
            if self.DEBUG:
                print("data_type not of allowed type")
            return "error"
        
        if data_type == "metricsBoolean":
            new_value = to_boolean_value(new_value)
        elif data_type == "metricsNumber":
            try:
                new_value = int(new_value)
            except:
                new_value = float(new_value)
                
        try:
            new_date = int(new_date)
            old_date = int(old_date)
            property_id = int(property_id)
        except:
            #if self.DEBUG:
            #    print("Error: the date and/or property strings could not be turned into an int")
            return "error"
        
        #if self.DEBUG:
        #    print("action: " + str(action))
        #    print("At old date " + str(old_date))
        #    print("and new date " + str(new_date))
        #    print("changing value to " + str(new_value))
        #    print("for property " + str(property_id))
        #    print("of type " + str(data_type))
        
        try:
            db = sqlite3.connect(self.log_db_path)
        except Exception as e:
            if self.DEBUG:
                print("Error opening log file: " + str(e))
            return "Error opening log file: " + str(e)
            
        try:
            cursor = db.cursor()
            
            if action == "change":
                cursor.execute("UPDATE " + data_type + " SET value=?,date=? WHERE date=? AND id=?", (new_value,new_date,old_date,property_id))
                if cursor.rowcount == 1:
                    db.commit()
                    #result = "ok"
                    result = []
                
                else:
                    return "error" #result = "error"
                    
                    
            elif action == "create":
                #if self.DEBUG:
                #    print("Creating a new data point")
                #INSERT INTO projects(name,begin_date,end_date) VALUES(?,?,?)
                #cursor.execute("INSERT INTO employees VALUES(1, 'John', 700, 'HR', 'Manager', '2017-01-04')"
                command = "INSERT INTO {}(id,date,value) VALUES({},{},{})".format(data_type, property_id, new_date, new_value)
                #if self.DEBUG:
                #    print("COMMAND = " + str(command))
                cursor.execute(command)
                #cursor.execute("INSERT INTO " + data_type + " VALUES ?,?,?", (property_id, new_date, new_value,))
                db.commit()
                
                # update cursor position?
                cursor.close()
                cursor = db.cursor()
                result = []

            db.close()
            return result
    
        except Exception as e:
            #if self.DEBUG:
            #    print("Error changing point data: " + str(e))
            try:
                db.close()
            except:
                pass
            return "Error changing point data: " + str(e)
        



        
    # DELETE POINT(S)
    # NOTE: turn timestamp into milliseconds version (as javascript does)
    
    def point_delete(self,property_id,data_type="error",start_date=0,end_date=0,action=None,value=None):

        result = []
        
        if property_id == None:
            if self.DEBUG:
                print("point_delete: no property ID provided")
            return "no property ID provided"
        
        if not data_type in ("metricsBoolean", "metricsNumber", "metricsOther"):
            if self.DEBUG:
                print("point_delete: data_type not of allowed type: " + str(data_type))
            return "data_type not of allowed type"

        
        
        if value != None:
            #value = float(value)
            
            if data_type == "metricsBoolean":
                value = to_boolean_value(value)
            elif data_type == "metricsNumber":
                try:
                    value = float(value)
                    #value = int(value)
                except:
                    if self.DEBUG:
                        print('value to float failed?')
                    return 'value to float failed?'
                    pass
                   # value = float(value)
            else:
                # I'm not sure there even are any logs like this at the moment
                value = float(value)
                   
        
        """
        try:
            new_date = int(new_date)
            old_date = int(old_date)
            property_id = int(property_id)
        except:
            #if self.DEBUG:
            #    print("Error: the date and/or property strings could not be turned into an int")
            return "error"
        """
        
        
        
        
        
        #if self.DEBUG:
        #    print("Delete from " + str(start_date))
        #    print("to " + str(end_date))
        #    print("for ID " + str(property_id))
        #    print("of data_type " + str(data_type))
        
        try:
            db = sqlite3.connect(self.log_db_path)
        except Exception as ex:
            if self.DEBUG:
                print("point_delete: error connecting to log database: " + str(ex))
            return "error connecting to log database"
            
        try:
            cursor = db.cursor()
            
            #if self.DEBUG:
            #    print("cursor.rowcount before deletion = " + str(cursor.rowcount))
            
            
            #if self.DEBUG:
            #    test = "DELETE FROM " + data_type + " WHERE id=? AND date>=? AND date<=?", (property_id,start_date,end_date,)
            #    print("QUERY: " + str(test))
            
            if action == 'delete-below':
                cursor.execute("DELETE FROM " + data_type + " WHERE id=? AND value<?", (property_id,value,))
            
            elif action == 'delete-above':
                #print("delete above value: " + str(value))
                cursor.execute("DELETE FROM " + data_type + " WHERE id=? AND value>?", (property_id,value,))
            
            # These two below aren't currently used. The issue is that the user might not have full understanding of which adjacent points have the same value, and delete more than planned.
            elif action == 'delete-and-below':
                cursor.execute("DELETE FROM " + data_type + " WHERE id=? AND value<=?", (property_id,value,))
                
            elif action == 'delete-and-above':
                cursor.execute("DELETE FROM " + data_type + " WHERE id=? AND value>=?", (property_id,value,))
            
            # In the future a user could even select a narrow band. Maybe called "value-between"?
            #elif action == 'delete-value-between-above':
                #cursor.execute("DELETE FROM " + data_type + " WHERE id=? AND value>=? AND value<=?", (property_id,start_date,end_date,))

            # All the other ones are based on a time window, and can be handled with one command because the JS pre-calculates the time range.
            # For a single point the start and end time are simply the same.
            else:
                # Dates must be real timestamps. SQLite considers every date to be smaller than an empty string, so a missing end date would delete the entire log.
                try:
                    start_date = int(start_date)
                    end_date = int(end_date)
                except (TypeError, ValueError):
                    db.close()
                    return "invalid start or end date"
                
                cursor.execute("DELETE FROM " + data_type + " WHERE id=? AND date>=? AND date<=?", (property_id,start_date,end_date,))
            
            if self.DEBUG:
                print("cursor.rowcount after deletion = " + str(cursor.rowcount))
            
            
            
            if cursor.rowcount > 0:
                if self.DEBUG:
                    print("point was found in the database. Rowcount: " + str(cursor.rowcount))
                
                db.commit()
                result = []
            else:
                if self.DEBUG:
                    print("Error, point(s) not found in the database?")
                result = "No matching point(s) found"
            
            #if self.DEBUG:
            #    print("log data after point_delete: " + str(result))
            db.close()
            return result
    
        except Exception as ex:
            if self.DEBUG:
                print("point_delete: error deleting a point: " + str(ex))
            try:
                db.close()
            except Exception as ex:
                if self.DEBUG:
                    print("point_delete: cleanly closing the log data database also failed: " + str(ex))
                pass
            return "Error deleting a point: " + str(ex)
        
        print("Privacy manager: I should not happen.")




    def internal_logs(self,action,filename):
        if self.DEBUG:
            print("in internal logs method. Filename: " + str(filename))

        result = []
        
        try:
            # First we delete what needs to be deleted.
            
            if action == "delete":
                for fname in os.listdir(self.log_dir_path):
                    print("log file: " + str(fname))
                    if fname.startswith("run-app.log.") and fname != "run-app.log":
                        print("- might delete this file")
                        if filename == "all":
                            try:
                                os.remove(os.path.join(self.log_dir_path, fname))
                                if self.DEBUG:
                                    print("File deleted")
                            except Exception as ex:
                                if self.DEBUG:
                                    print("Could not delete file: " + str(ex))
                        elif str(filename) == str(fname):
                            if self.DEBUG:
                                print("WILL DELETE A SINGLE FILE: " + str(filename))
                            try:
                                os.remove(os.path.join(self.log_dir_path, fname))
                                if self.DEBUG:
                                    print("File deleted")
                            except Exception as ex:
                                if self.DEBUG:
                                    print("Could not delete file: " + str(ex))
        
            # Secondly, we send a list of (remaining) existing files.
            for fname in os.listdir(self.log_dir_path):
                if fname.startswith("run-app.log.") and fname != "run-app.log":
                    result.append(fname)
                        
                        
        except Exception as ex:
            if self.DEBUG:
                print("Error in log handler: " + str(ex))

        return result


    def unload(self):
        if self.DEBUG:
            print("Shutting down")
        self.running = False
        if self.printer != None:
            self.printer.disconnect()



    def scan_bluetooth(self):
        """ Checks what bluetooth devices are available"""
        if self.DEBUG:
            print("Starting Bluetooth printer scan")
        
        result = False
        try:
            command = "sudo hcitool scan"
            # TODO: add timeout? Switch to bluetoothctl?
            #sudo timeout -s SIGINT 5s hcitool -i hci0 lescan > file.txt
            
            for line in self.run_command_with_lines(command):
                line = line.lower().strip()
                if self.DEBUG:
                    print(str(line))
                
                if 'peripage' in line:
                    result = True
                    if self.DEBUG:
                        print("Peripage printer spotted in Bluetooth scan!")
                    mac_address = extract_mac(line)
                    if self.DEBUG:
                        print("printer mac: " + str(mac_address))
                    
                    if mac_address != self.persistent_data['printer_mac']:
                        self.release_printer()
                    
                    self.persistent_data['printer_mac'] = mac_address
                    self.persistent_data['printer_name'] = 'PeriPage printer'
                    try:
                        potential_name = line.rsplit('\t', 1)[1]
                        #print("potential name: X" + str(potential_name) + "X")
                        if 'peripage' in potential_name:
                            #print("printer name: " + str(potential_name))
                            self.persistent_data['printer_name'] = potential_name
                    except Exception as ex:
                        print("Error extracting printer name: " + str(ex))
                    
                    self.save_persistent_data()
                    self.create_printer()
                            
        except Exception as e:
            if self.DEBUG:
                print("Error during Bluetooth printer scan: " + str(e))
        
        if self.DEBUG:
            print("no longer doing Bluetooth scan")
        
        self.doing_bluetooth_scan = False
        
        return result
        
        
    def print_test(self):
        try:
            if self.DEBUG:
                print("doing printer test")
            self.connect_to_printer()
            
            if self.printer.isConnected():
                
                #if self.DEBUG:
                #    print("print_test: printer is connected. Printing Hello World.")
                #    self.printer.printBreak(1)
                #else:
                #    self.printer.writeASCII('Hello World\n')
                #    self.printer.printBreak(100)
                return True
            
        except Exception as ex:
            print("testprint error: " + str(ex))
        
        return False
        
        
        
    def create_printer(self):
        """ Creates the printer object. The clock thread will then connect to it. """
        if self.printer == None and self.persistent_data['printer_mac'] != '':
            if self.DEBUG:
                print("creating printer object with mac: " + str(self.persistent_data['printer_mac']))
            os.makedirs(self.external_picture_drop_dir, exist_ok=True)
            self.printer_disconnected_counter = self.printer_disconnected_retry_delay # let the clock connect right away
            self.printer = ppa6.Printer(self.persistent_data['printer_mac'], ppa6.PrinterType.A6p)
            #self.printer.setTimeout(8) # seconds for bluetooth connection timeout


    def release_printer(self):
        """ Disconnects from the current printer and forgets about it, so that another one can be used """
        old_printer = self.printer
        self.printer = None
        self.printer_connected = False
        self.power_timeout_set = False
        self.last_printer_check_time = 0
        self.printer_disconnected_retry_delay = 30
        try:
            if old_printer != None:
                old_printer.disconnect()
            if self.adapter != None and 'printer_connected' in self.adapter.thing.properties:
                self.adapter.thing.properties['printer_connected'].update(False)
        except Exception as ex:
            print("Error while disconnecting from printer: " + str(ex))


    def connect_to_printer(self):
        if self.DEBUG:
            print("in connect_to_printer")
            
        if time_module.time() - self.last_printer_check_time < 5:
            if self.DEBUG:
                print("connected check was already recently performed, skipping doing it again.")
            return self.printer_connected
            
        self.busy_connecting_to_printer = True
        try:
            self.create_printer()
            
            if self.printer != None:
                if self.DEBUG:
                    print("printer object exists")
                self.printer_connected = self.printer.isConnected()
                if self.DEBUG:
                    print("self.printer_connected: " + str(self.printer_connected))
                if self.printer_connected == False:
                    if self.DEBUG:
                        print("Printer is not connected. Will attempt to reconnect.")
                    try:
                        self.printer.reconnect()
                        self.printer.reset()
                    except Exception as ex:
                        if self.DEBUG:
                            print("printer.reconnect didn't work, trying connect instead. Error: " + str(ex))
                        try:
                            self.printer.connect()
                            self.printer.reset()
                        except Exception as ex:
                            if self.DEBUG:
                                print("printer.reconnect also didn't work. Error: " + str(ex))
                        
                self.last_printer_check_time = time_module.time()
                        
                
                if self.printer_connected == False:
                    time_module.sleep(1)
                    self.printer_connected = self.printer.isConnected()
                    
                if self.printer_connected:
                    self.printer_connection_counter = 0
                    
                    if self.power_timeout_set == False:
                        self.power_timeout_set = True
                        try:
                            self.printer.setPowerTimeout(300) # minutes. Tells device to stay awake. 300 minutes = 5 hours
                            if self.DEBUG:
                                print("doing sudo bluetoothctl trust")
                            os.system('sudo bluetoothctl trust ' + str(self.persistent_data['printer_mac']))
                        except Exception as ex:
                            if self.DEBUG:
                                print("setPowerTimeout error: " + str(ex))
                                
                    
                    
                    if self.DEBUG:
                        try:
                            print(f'Name: {self.printer.getDeviceName()}')
                            print(f'S/N: {self.printer.getDeviceSerialNumber()}')
                            print(f'F/W: {self.printer.getDeviceFirmware()}')
                            print(f'Battery: {self.printer.getDeviceBattery()}%')
                            print(f'H/W: {self.printer.getDeviceHardware()}')
                            print(f'MAC: {self.printer.getDeviceMAC()}')
                        except Exception as ex:
                            if self.DEBUG:
                                print("Debug only Error while asking the printer for details: " + str(ex))
                        
                else:
                    if self.DEBUG:
                        print("ERROR, was unable to (re)connect to the printer")
                
                # update thing property
                if self.adapter != None:
                    if 'printer_connected' in self.adapter.thing.properties:
                        self.adapter.thing.properties['printer_connected'].update(self.printer_connected)
                    
            else:
                if self.DEBUG:
                    print("printer has not been set up yet.")
                        
        except Exception as ex:
            print("error setting up printer: " + str(ex))
            self.printer_connected = False

        self.busy_connecting_to_printer = False

        return self.printer_connected


    def print_image_file(self,filename, print_rotation=0):
        # Prints a picture from the drop-off location. Logs are printed by log_printer.py
        with self.printer_lock:
            return self.send_image_file(filename, print_rotation)


    def send_image_file(self,filename, print_rotation=0):
        # Returns True only if the image was sent to the printer without errors.
        printed = False
        try:
            if self.printer.isConnected() == False:
                if self.DEBUG:
                    print("Print_image_file: attempting to (re)connect to printer")
                self.connect_to_printer()
        
            if self.printer.isConnected():
                if self.DEBUG:
                    print("print_now: printer is connected!")
                try:
                    #print(f'Full: {printer.getDeviceFull()}')
                    self.printer_connection_counter = 0
                    
                    printer_contrast_number = 2
                    if self.persistent_data['printer_contrast'] == 'medium':
                        printer_contrast_number = 1
                    elif self.persistent_data['printer_contrast'] == 'low':
                        printer_contrast_number = 0
                    self.printer.setConcentration(printer_contrast_number)
            
            
                    img = None
            
                    try:
                        img = Image.open(filename).convert('RGBA') #self.chart_png_file_path
                
                        if self.DEBUG:
                            print("actual print rotation: " + str(print_rotation))
                
                        if print_rotation != 0:
                            if self.DEBUG:
                                print("rotating image")
                            img2 = img.rotate(print_rotation, expand=True)
                        else:
                            img2 = img
                        
                    except Exception as ex:
                        print('Error rotating image: ' + str(ex))

                    # check if image exists.
            
                    if self.DEBUG:
                        print("Printing log image now")
                    self.printer.printImage(img2, resample=Image.LANCZOS) # ANTIALIAS was removed in Pillow 10
            
                    if self.DEBUG:
                        print("printing break")
                    self.printer.printBreak(100)
                    printed = True
                    
                except Exception as ex:
                    print("Error rotating and printing: " + str(ex))
            
                try:
                    os.remove(filename)
                    if self.DEBUG:
                        print("printed file has been deleted: " + str(filename))
                        
                except Exception as ex:
                    if self.DEBUG:
                        print("Warning, could not delete generated image:" + str(ex))
            
                return printed
            
            else:
                if self.DEBUG:
                    print("print_now: error, not connected to printer")
                return False
                
        except Exception as ex:
            print("Error in print_image_file: " + str(ex))
            return False
            


    def save_persistent_data(self):
        if self.DEBUG:
            print("Saving to persistence data store at path: " + str(self.persistence_file_path))
            
        try:
            with self.save_lock:
                # Write to a temporary file first, so that a power cut can't damage the settings
                temporary_path = self.persistence_file_path + '.tmp'
                with open(temporary_path, 'w') as f:
                    json.dump( self.persistent_data, f )
                os.replace(temporary_path, self.persistence_file_path)
                if self.DEBUG:
                    print("Data stored")
                return True

        except Exception as ex:
            if self.DEBUG:
                print("Error: could not store data in persistent store: " + str(ex) )
                print(str(self.persistent_data))
            return False






#
#  Quick delete thing + filter
#

    # Deletes data from ALL logs for the last few minutes/hours
    # Returns True only if every log could be cleaned
    def quick_delete_filter(self,duration):
        all_deleted = False
        if self.DEBUG:
            print("in quick delete")
        try:
            if self.DEBUG:
                print("in quick delete filter, with duration: " + str(duration))
        
            # These methods return a string if there was an error
            all_deleted = not isinstance(self.get_logs_list(), str)
        
            current_time = int(time_module.time()) * 1000
            early_time = current_time - (duration * 60 * 1000) # milliseconds
            if self.DEBUG:
                print("early_time: " + str(early_time))
        
            for log_id, log_data_type in self.data_types_lookup_table.items():
                if self.DEBUG:
                    print("x")
                    print("quick deleting. Log_id: " + str(log_id) + ", data_type: " + str(log_data_type) + ", early_time: " + str(early_time) + ", current_time: " + str(current_time))
                outcome = self.point_delete(log_id,log_data_type, early_time, current_time * 1000)
                if isinstance(outcome, str) and outcome != "No matching point(s) found": # having nothing to delete is fine
                    print("Quick delete: could not delete data from log " + str(log_id) + ": " + str(outcome))
                    all_deleted = False
            
        except Exception as ex:
            print("error in quick_delete_filter: " + str(ex))
            all_deleted = False
        
        try:
            if all_deleted:
                self.adapter.send_pairing_prompt("Deleted the last " + str(duration) + " minutes of log data")
            else:
                self.adapter.send_pairing_prompt("Not all log data could be deleted. Please try again.")
        except Exception as ex:
            print("Error sending quick delete message: " + str(ex))
        
        return all_deleted



    def duration_name_to_int_lookup(self,duration_string):
        if self.DEBUG:
            print("in duration_name_to_int_lookup. String: " + str(duration_string))
        for key, value in self.duration_lookup_table.items():
            if value == duration_string:
                if self.DEBUG:
                    print("Duration reverse lookup success. Returning: " + str(key))
                return int(key)
        return None


    def get_duration_names_list(self):
        duration_names = []
        for key, value in self.duration_lookup_table.items():
            duration_names.append(value)
        return duration_names


    def thing_delete_button_pushed(self):
        if self.DEBUG:
            print("in thing_delete_button_pushed")
        #self.adapter.send_pairing_prompt("Deleted the last " + "xx" + " minutes of log data")
        self.quick_delete_filter(self.persistent_data['duration'])









    def run_command_with_lines(self,command):
        try:
            p = subprocess.Popen(command,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE,
                                shell=True)
            # Read stdout from subprocess until the buffer is empty !
            for bline in iter(p.stdout.readline, b''):
                line = bline.decode('utf-8') #decodedLine = lines.decode('ISO-8859-1')
                line = line.rstrip()
                if line: # Don't print blank lines
                    yield line
                
            # This ensures the process has completed, AND sets the 'returncode' attr
            while p.poll() is None:                                                                                                                                        
                time_module.sleep(.1) #Don't waste CPU-cycles
            # Empty STDERR buffer
            err = p.stderr.read()
            if p.returncode == 0:
                yield("Command success")
                return True
            else:
                # The run_command() function is responsible for logging STDERR 
                if len(err) > 1:
                    yield("Command failed with error: " + str(err.decode('utf-8')))
                    return False
                yield("Command failed")
                return False
                #return False
        except Exception as ex:
            print("Error running shell command: " + str(ex))
    






def moment_has_passed(moment, last_check, now):
    """ Returns True if the moment occured since the last check. Moments from over ten minutes ago are skipped, since then the system clock has likely jumped. """
    return moment is not None and last_check < moment <= now and now - moment < timedelta(minutes=10)


def to_boolean_value(value):
    """ Normally 0 or 1. After pruning it can be a fraction: 0.37 means it was on for 37 percent of the time. """
    value = min(1, max(0, float(value)))
    return int(value) if value in (0, 1) else value


def extract_mac(line):
    #p = re.compile(r'(?:[0-9a-fA-F]:?){12}')
    p = re.compile(r'((([a-zA-z0-9]{2}[-:]){5}([a-zA-z0-9]{2}))|(([a-zA-z0-9]{2}:){5}([a-zA-z0-9]{2})))')
    # from https://stackoverflow.com/questions/4260467/what-is-a-regular-expression-for-a-mac-address
    return re.findall(p, line)[0][0]

def valid_mac(mac):
    return mac.count(':') == 5 and \
        all(0 <= int(num, 16) < 256 for num in mac.rstrip().split(':')) and \
        not all(int(num, 16) == 255 for num in mac.rstrip().split(':'))




