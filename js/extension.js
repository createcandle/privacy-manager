(function() {
    class PrivacyManager extends window.Extension {
        constructor() {
            super('privacy-manager');
            //console.log("Adding privacy manager to menu");
            this.addMenuEntry('Privacy Manager');

            this.debug = false;
            
            this.content = '';
            this.thing_title_lookup_table = [];

            this.min_time = new Date().getTime(); // Can only go down from here
            this.max_time = new Date(0); // Can only go up from here

            var latest_property_id = 4;

            fetch(`/extensions/${this.id}/views/content.html`)
                .then((res) => res.text())
                .then((text) => {
                    this.content = text;
                    if (document.location.href.endsWith("privacy-manager")) {
                        this.show();
                    }
                })
                .catch((e) => console.error('Failed to fetch content:', e));
        }




    
        generate_things_overview(scene_name){
            
            document.getElementById('extension-privacy-manager-view').scrollTop = 0;
            
            let list_el = document.getElementById('extension-privacy-manager-things-list-container');
            list_el.innerHTML = "";
            var at_least_on_thing_shown = false; // how many things with settings are shown in the UI
            
    		// Pre populating the original item that will be clones to create new ones
    	    API.getThings().then((things) => {
			
                things.sort((a, b) => (a.title.toLowerCase() > b.title.toLowerCase()) ? 1 : -1) // sort alphabetically
            
    			this.all_things = things;
    			if(this.debug){
                    console.log("privacy_manager: debug: all things: ", things);
                }
			    
    			// pre-populate the hidden 'new' item with all the thing names
    			var thing_ids = [];
    			var thing_titles = [];
			
    			for (let key in things){

                    if( things[key].hasOwnProperty('properties') ){ // things without properties should be skipped (edge case)
                        
        				var thing_title = 'unknown';
        				if( things[key].hasOwnProperty('title') ){
        					thing_title = things[key]['title'];
        				}
        				else if( things[key].hasOwnProperty('label') ){ // very old addons sometimes used label instead of title
        					thing_title = things[key]['label'];
        				}
				
        				
        				
			
        				var thing_id = things[key]['href'].substr(things[key]['href'].lastIndexOf('/') + 1);
                        if(this.debug){
                            console.log("thing_id: ", thing_id);
                            console.log("thing_title: ", thing_title);
                        }
                        
                        if(thing_id == 'scenes-thing'){
                            //console.log("FOUND IT scenes-thing");
                            continue;
                        }
                        
                        if (thing_id.startsWith('highlights-') ){
    						//console.log(thing_id + " starts with highlight-, so skipping.");
    						continue;
                        }
                        
                        //console.log("thing_title and ID: ", thing_title, thing_id);
                        
                        
        				//thing_ids.push( things[key]['href'].substr(things[key]['href'].lastIndexOf('/') + 1) );

                        var thing_container = document.createElement('div');
                        thing_container.classList.add('extension-privacy-manager-things-edit-item')
                        thing_container.dataset.thing_id = thing_id;
                        
                        thing_container.setAttribute('id','extension-privacy-manager-things-' + thing_id + '-container');
                        
                        /*
                        var thing_checkbox = document.createElement('input');
                        thing_checkbox.type = "checkbox";
                        thing_checkbox.name = 'extension-privacy-manager-things-' + thing_id;
                        thing_checkbox.id = 'extension-privacy-manager-things-' + thing_id;
                        thing_checkbox.classList.add('extension-privacy-manager-things-edit-item-thing-checkbox');
                        */
                        
                        var thing_label = document.createElement('h4');
                        //thing_label.htmlFor = 'extension-privacy-manager-things-' + thing_id;
                        //label.appendChild(checkbox);
                        thing_label.appendChild(document.createTextNode(thing_title));
                
                    
                    
                        // ADD PROPERTIES CONTAINER TO THE THING CONTAINER
                    
                        var properties_container = document.createElement('div');
                        properties_container.classList.add('extension-privacy-manager-things-edit-item-properties');
                        properties_container.setAttribute('id','extension-privacy-manager-things-' + thing_id + '-properties');
                        
                        
                        thing_container.appendChild(thing_label);
                        thing_container.appendChild(properties_container);
                        
                        // Append edit view to the dom
                        document.getElementById('extension-privacy-manager-things-list-container').appendChild(thing_container);
                        
                        
                        
                        var found_write_property = false;
                        let properties = things[key]['properties'];
                		for (let prop in properties){
                			//console.log(properties[prop]);
                			var property_title = 'unknown';
                			if( properties[prop].hasOwnProperty('title') ){
                				property_title = properties[prop]['title'];
                			}
                			else if( properties[prop].hasOwnProperty('label') ){
                				property_title = properties[prop]['label'];
                			}
			
                			var property_id = properties[prop]['forms'][0]['href'].substr(properties[prop]['forms'][0]['href'].lastIndexOf('/') + 1);
                            //console.log("property_id: ", property_id);
                            
                            var read_only = false;
                            if( typeof properties[prop]['readOnly'] != 'undefined'){
                                if(properties[prop]['readOnly'] == true){
                                    read_only = true;
                                }
                            }
                            
                            if(read_only == false){
                                
                                if(property_title != 'Data collection' && property_title != 'Data mute' && property_title != 'Data blur'){
                                    continue;
                                }
                                
                                let my_thing_id = thing_id;
                                let my_property_id = property_id;
                                let my_property_title = property_title;
                                //console.log("my_thing_id early: ", my_thing_id);
                                
                                try{
                                    // get actual current value of the property
                                    API.getJson('/things/' + my_thing_id + '/properties/' + my_property_id)
                                    .then((prop2) => {
                                 
                                        // Older gateways wrap the value in an object: {property_id: value}
                                        const wrapped = prop2 !== null && typeof prop2 == 'object' && prop2.hasOwnProperty(my_property_id);
                                        if(wrapped){
                                            prop2 = prop2[my_property_id];
                                        }
                                        
                                        if(prop2 !== null && typeof prop2 == 'object'){
                                            if(this.debug){
                                                console.log("privacy manager debug: unexpected property value: ", my_property_id, prop2);
                                            }
                                        }
                                        else{
                                            if(prop2 == null && this.debug){
                                                console.log(my_property_id + " WAS NULL");
                                            }
                                        
                                            let property_value = prop2; //properties[prop]['value'];
                                            if(property_value == null){
                                                property_value = 'unknown';
                                            }
                                
                                            if(this.debug){
                                                console.log("privacy manager debug: property and property_value: ", properties[prop], property_value);
                                            }
                                
                                            // Create container for property
                                            var property_container = document.createElement('div');
                                            property_container.classList.add('extension-privacy-manager-things-edit-item-property');
                                            property_container.dataset.property_id = property_id
                                
                                            // Property is part of scene checkbox
                                            /*
                                            var property_checkbox = document.createElement('input');
                                            property_checkbox.type = "checkbox";
                                            property_checkbox.name = 'extension-privacy-manager-things-' + thing_id + '---' + property_id;
                                            property_checkbox.id = 'extension-privacy-manager-things-' + thing_id + '---' + property_id;
                                            property_checkbox.classList.add('extension-privacy-manager-things-edit-item-property-checkbox');
                                            */
                                
                                
                                            // Create label for property
                                            var property_label_el = document.createElement('label');
                                            property_label_el.htmlFor = 'extension-privacy-manager-things-' + thing_id + '---' + property_id;
                                            property_label_el.appendChild(document.createTextNode(my_property_title));
                                
                                
                                
                                
                                            // Create input element for the property value
                                            var input_el = document.createElement('input');
                                            input_el.name = 'extension-privacy-manager-things-' + thing_id + '-----' + property_id;
                                            input_el.id = 'extension-privacy-manager-things-' + thing_id + '-----' + property_id;
                                            input_el.classList.add('extension-privacy-manager-things-edit-item-property-value');
                                            input_el.dataset.thing_id = thing_id;
                                            input_el.dataset.property_id = property_id;
                    			
                                            // Number property
                                			if( properties[prop]['type'] == 'integer' || properties[prop]['type'] == 'float' || properties[prop]['type'] == 'number'){
                                                // If a property is a number
                			                    //console.log("number property spotted");
                                                input_el.type = "number";
                                			}
                                
                                            // Boolean property
                                            else if( properties[prop]['type'] == 'boolean'){
                                                //console.log("boolean property spotted");
                                                input_el = document.createElement('select');
                                                input_el.name = 'extension-privacy-manager-things-' + thing_id + '-----' + property_id;
                                                input_el.id = 'extension-privacy-manager-things-' + thing_id + '-----' + property_id;
                                                input_el.classList.add('extension-privacy-manager-things-edit-item-property-value');
                                                input_el.classList.add('extension-privacy-manager-dropdown');
                                                input_el.classList.add('localization-select');
                                    
                                    
                                    
                                                input_el.dataset.thing_id = thing_id;
                                                input_el.dataset.property_id = property_id;
                                    
                                                var unknown_option = document.createElement("option");
                                                unknown_option.value = 'unknown';
                                                unknown_option.text = 'Unknown';
                                                if(property_value.toString() == unknown_option.value){
                                                    unknown_option.selected = true;
                                                }
                                                input_el.appendChild(unknown_option);
                                    
                                                var true_option = document.createElement("option");
                                                true_option.value = 'true';
                                                true_option.text = 'True';
                                                if(property_value.toString() == true_option.value){
                                                    true_option.selected = true;
                                                }
                                                input_el.appendChild(true_option);
                                    
                                                var false_option = document.createElement("option");
                                                false_option.value = 'false';
                                                false_option.text = 'False';
                                                if(property_value.toString() == false_option.value){
                                                    false_option.selected = true;
                                                }
                                                input_el.appendChild(false_option);
                                    
                                    
                                                if(at_least_on_thing_shown == false){
                                                    at_least_on_thing_shown = true;
                                                    document.getElementById('extension-privacy-manager-no-things-warning').style.display = 'none';
                                                };
                                            }
                                
                                            // Color property
                                            else if( properties[prop]['type'] == 'color'){
                                                //console.log("color property spotted");
                                                input_el.type = "color";
                                            }
                                
                                            // String property
                                            else if( properties[prop]['type'] == 'string'){
                                                //console.log("string property spotted");
                                                input_el.type = "text";
                                    
                                                if(property_id == "color"){
                                                    input_el.type = "color";
                                                }
                                    
                                                if (typeof properties[prop]['enum'] != 'undefined'){
                                                    //console.log('enum spotted');
                                        
                                                    input_el = document.createElement('select');
                                                    input_el.name = 'extension-privacy-manager-things-' + thing_id + '-----' + property_id;
                                                    input_el.id = 'extension-privacy-manager-things-' + thing_id + '-----' + property_id;
                                                    input_el.classList.add('extension-privacy-manager-things-edit-item-property-value');
                                                    input_el.classList.add('extension-privacy-manager-dropdown');
                                                    input_el.classList.add('localization-select');
                                                    input_el.dataset.thing_id = thing_id;
                                                    input_el.dataset.property_id = property_id;
                                        
                                                    for (var i = 0; i < properties[prop]['enum'].length; i++) {
                                                        var option = document.createElement("option");
                                                        option.value = properties[prop]['enum'][i];
                                                        option.text = properties[prop]['enum'][i];
                                                        if(property_value == option.value){
                                                            option.selected = true;
                                                        }
                                                        input_el.appendChild(option);
                                                    }
                                        
                                                    if(at_least_on_thing_shown == false){
                                                        at_least_on_thing_shown = true;
                                                        document.getElementById('extension-privacy-manager-no-things-warning').style.display = 'none';
                                                    };
                                        
                                                }
                                            }
                                
                                            // unsupported property
                                            else{
                                                if(this.debug){
                                                    console.log("Scenes: Warning, unsupported property type. Skipping");
                                                }
                                                //continue;
                                            }
                                
                                            // Automatically check the checkbox if the property is changed
                                            let last_value = input_el.value;
                                            input_el.addEventListener('change', (event) => {
                    	                        if(this.debug){
                    	                            console.log("privacy manager: things: property value changed. Event: ", event);
                    	                            console.log("input_el: ", input_el);
                                                    console.log("event.target.value: ", event.target.value);
                                                }
                                    
                                    
                                                // The gateway only accepts values of the correct type
                                                const type = properties[prop]['type'];
                                                const chosen_value = event.target.value;
                                                let new_value = chosen_value;
                                                if(type == 'boolean'){
                                                    new_value = chosen_value == 'true';
                                                }
                                                else if(type == 'integer' || type == 'float' || type == 'number'){
                                                    new_value = parseFloat(chosen_value);
                                                }
                                                
                                                if((type == 'boolean' && chosen_value == 'unknown') || Number.isNaN(new_value)){
                                                    input_el.value = last_value;
                                                    return;
                                                }
                                                
                                                API.putJson(`/things/${my_thing_id}/properties/${my_property_id}`, wrapped ? {[my_property_id]: new_value} : new_value)
                                                .then(() => {
                                                    last_value = chosen_value;
                                                })
                                                .catch((err) => {
                                                    console.log("Privacy manager: error changing privacy setting: ", err);
                                                    input_el.value = last_value;
                                                    this.show_message('The setting could not be changed.');
                                                });
                                    
                                                //console.log("event.currentTarget.parentNode: ", event.currentTarget.parentNode);
                                                //const parent_el = event.currentTarget.closest('.extension-privacy-manager-things-edit-item-property');
                                                //const checkbox_sibling = parent_el.getElementsByClassName('extension-privacy-manager-things-edit-item-property-checkbox')[0];
                                                //checkbox_sibling.checked = true;
                                            });
                                
                                
                                            // Add property element to the property container
                                            //property_container.appendChild(property_checkbox);
                                            property_container.appendChild(property_label_el);
                                            property_container.appendChild(input_el);
                                
                                            document.getElementById('extension-privacy-manager-things-' + my_thing_id + '-properties').appendChild(property_container);
                                            document.getElementById('extension-privacy-manager-things-' + my_thing_id + '-container').style.display = 'block';
                                
                                
                                            // Add the property container to the thing container
                                            //properties_container.appendChild(property_container);
                                        
                                        }
                            
                            
                                    })
                                    .catch((err) => {
                                        console.log("privacy manager: generating things overview: API error getting fresh property value. Device probably not connected: ", err);
                                    });
                                    found_write_property = true;
                                }
                                catch(e){
                                    if(this.debug){
                                        console.log("Privacy manager: Error getting fresh privacy-related property value: ", e);
                                    }
                                }
                                
                                
                                
                            }
                			
                		}
                    
                        /*
                        // Add thing container to the edit overview
                        if(found_write_property){
                            //thing_container.appendChild(thing_checkbox);
                            thing_container.appendChild(thing_label);
                            thing_container.appendChild(properties_container);
                            
                            // Append edit view to the dom
                            document.getElementById('extension-privacy-manager-things-list-container').appendChild(thing_container);
                        }
                        else{
                            if(this.debug){
                                console.log('scenes:debug: thing has no writeable properties: ', thing_id);
                            }
                        }
                        */

                    }
    			}
    	    });
            
        } // end of edit_scene
    
    











        // Sculptor things list
        create_sculptor_thing_list(logs_list, things_loaded=true) {
            if(this.debug){
                console.log("privacy manager: in create_sculptor_thing_list. logs_list: ", logs_list);
            }
            
            try{
                const pre = document.getElementById('extension-privacy-manager-response-data');
                const thing_list = document.getElementById('extension-privacy-manager-thing-list');
                thing_list.innerHTML = "";

                /*
                logs_list = logs_list.sort((a, b) => {
                  return a.localeCompare(b, undefined, {sensitivity: 'base'});
                });
                */


                for (var key in logs_list) {
                    //console.log(key);
                    logs_list[key]['nice_name'] = this.get_log_title(logs_list[key]['id'], logs_list[key]['name'], things_loaded);
                }
            
                // Sort the list
                /*
                logs_list = logs_list.sort((a, b) => {
                  return a.localeCompare(b, undefined, {sensitivity: 'base'});
                });
                */
                /*
                logs_list = new Array([...logs_list].sort(([k, v], [k2, v2])=> {
                    if(typeof v.nicename != 'undefined' && typeof v2.nicename != 'undefined'){
                        const v_nicename = v.nicename.toLowerCase();
                        const v2_nicename = v2.nicename.toLowerCase();
                        if (v_nicename > v2_nicename) {
                          return 1;
                        }
                        if (v_nicename < v2_nicename) {
                          return -1;
                        }
                        return 0;
                    }
                }));
                */
            
            
                // Sort the logs list by nice name
                function alphabetical_sort(a,b) {
                    if(typeof a.nice_name != 'undefined' && typeof b.nice_name != 'undefined'){
                        const a_nicename = a.nice_name.toLowerCase();
                        const b_nicename = b.nice_name.toLowerCase();
                        if (a_nicename > b_nicename) {
                          return 1;
                        }
                        if (a_nicename < b_nicename) {
                          return -1;
                        }
                        return 0;
                    }else{
                        console.warn('alphabetical_sort: no nicename in object');
                    }
                }
                logs_list.sort(alphabetical_sort);
                this.sculptor_logs = logs_list;
                if(this.debug){
                    console.log("sorted logs list with nicenames: ", logs_list);
                }
            
                for (var key in logs_list) {
                    //console.log(key);
                    //var dataline = JSON.parse(logs_list[key]['name']);
                    //console.log(Object.keys(dataline));

                    //var this_object = this;
                    //console.log(this_object);
                
                    var node = document.createElement("LI"); // Create a <li> node
                    node.setAttribute("data-property-id", logs_list[key]['id']);
                    node.setAttribute("data-data-type", logs_list[key]['data_type']);
            
                    /*
                    var human_readable_thing_title = dataline['thing'];
                    if (human_readable_thing_title in this.thing_title_lookup_table) {
                        human_readable_thing_title = this.thing_title_lookup_table[human_readable_thing_title];
                    }
                    */
            
                    //const nice_name = this.get_thing_and_property_string(dataline['thing'],dataline['property']);
                    //console.log("nice name: " + nice_name);
                    var textnode = document.createTextNode( logs_list[key]['nice_name']); // Create a text node
                    node.appendChild(textnode);
            
                    node.onclick = (event) => {
                        document.getElementById('extension-privacy-manager-thing-options').style.display = 'none';
                        this.thing_list_click(event.target);
                    };
            
                    thing_list.appendChild(node);
                }
                pre.innerText = "";
            }
            catch(e){
                console.log("Privacy manager: error in create_sculptor_thing_list: ", e);
            }
        }



        // Loads a log and shows it. Large logs are too much for the browser, so the controller then only sends the lowest and highest point of each moment in time.
        // Zooming in loads more detail. To keep looking at the same period, provide it as view.
        load_thing_data(property_id, data_type, view=null) {
            const dataviz_el = document.getElementById('extension-privacy-manager-thing-dataviz');
            this.sculptor_request = (this.sculptor_request || 0) + 1; // if another log is selected in the meantime, then the response is ignored
            const request = this.sculptor_request;
            document.getElementById("extension-privacy-manager-sculptor-loading-data").style.display = 'flex';
            dataviz_el.style.opacity = .5;
            
            return window.API.postJson(
                `/extensions/${this.id}/api/get_property_data`, {
                    'property_id': property_id,
                    'data_type': data_type
                }
            ).then((body) => {
                if(request != this.sculptor_request){return}
                if(body['state'] != 'ok'){
                    throw new Error(body['data']);
                }
                dataviz_el.style.opacity = 1;
                this.display_thing_data(property_id, data_type, body['data'], view);
            }).catch((e) => {
                if(request != this.sculptor_request){return}
                console.log("Privacy manager: error getting property data: ", e);
                dataviz_el.style.opacity = 1;
                document.getElementById("extension-privacy-manager-sculptor-loading-data").style.display = 'none';
                document.getElementById('extension-privacy-manager-response-data').innerText = 'The data could not be loaded. Please try again.';
                document.getElementById('extension-privacy-manager-response').style.display = 'block';
            });
        }


        display_thing_data(property_id, data_type, log_data, view=null) { // Uses json to generate dataviz
            
            try{
                const request = this.sculptor_request;
                document.getElementById("extension-privacy-manager-sculptor-loading-data").style.display = 'none';
                document.getElementById('extension-privacy-manager-response').style.display = 'none';
                
                const has_data = log_data.points.length > 0;
                document.getElementById('extension-privacy-manager-no-data-available').style.display = has_data ? 'none' : 'block';
                document.getElementById("extension-privacy-manager-thing-dataviz-svg").style.display = has_data ? 'block' : 'none';
                document.getElementById('extension-privacy-manager-sculptor-zoom').style.display = has_data ? 'flex' : 'none';
                document.getElementById('extension-privacy-manager-sculptor-hoverer').style.display = 'none';
                
                var svg = d3.select("#extension-privacy-manager-thing-dataviz-svg");
                svg.selectAll("*").remove();
                svg.on('.zoom', null);
                if(!has_data){
                    return;
                }

                // Dimensions and margins
                //var width = +svg.attr("width")
                var width = document.getElementById('extension-privacy-manager-thing-dataviz').offsetWidth - 10;
                //console.log("offsetWidth = " + width);
                document.getElementById('extension-privacy-manager-thing-dataviz-svg').style.width = width + "px";
                //console.log();

                var height = +svg.attr("height")

                width = width - 60;
                height = height - 50;

                //var margin = {top: (0.1*width), right: (0.1*width), bottom: (0.1*width), left: (0.1*width)};
                //var margin = {top: 0, right: (0.1*width), bottom: (0.1*width), left: (0.1*width)};
                var margin = {
                    top: 10,
                    right: 10,
                    bottom: 0,
                    left: 50
                };

                // create a clipping region 
                svg.append("defs").append("clipPath")
                    .attr("id", "clip")
                    .append("rect")
                    .attr("width", width)
                    .attr("height", height);

                // The date range of the entire log. This is used when deleting data.
                var minimum_time = new Date(log_data.first);
                var maximum_time = new Date(log_data.last);
                this.min_time = minimum_time;
                this.max_time = maximum_time;

                // create scale objects
                var xScale = d3.scaleTime()
                    //.domain(d3.extent(date_array))
                    .domain([minimum_time, maximum_time])
                    .range([0, width]);
                var yScale = d3.scaleLinear()
                    .domain([log_data.low - 1, log_data.high + 1]) // a bit more space at the top and bottom
                    .range([height, 0]);

                // create axes
                var xAxis = d3.axisBottom(xScale);
                //.ticks(20, "s");


                var yAxis = d3.axisLeft(yScale)
                    .ticks(20, "s");

                // Draw Axis
                var gX = svg.append('g')
                    .attr('transform', 'translate(' + margin.left + ',' + (margin.top + height) + ')')
                    .call(xAxis);
                var gY = svg.append('g')
                    .attr('transform', 'translate(' + margin.left + ',' + margin.top + ')')
                    .call(yAxis);

                // Rectangle for the zoom function
                var rectangle_overlay = svg.append("rect")
                    .attr("width", width)
                    .attr("height", height)
                    .style("fill", "none")
                    .style("pointer-events", "all")
                    .attr('transform', 'translate(' + margin.left + ',' + margin.top + ')')

                // Create datapoints holder
                var points_g = svg.append("g")
                    .attr('transform', 'translate(' + margin.left + ',' + margin.top + ')')
                    .attr("clip-path", "url(#clip)")
                    .classed("points_g", true);


                // Draws the points, and connects them to the mouse events
                var current_xScale = xScale;
                const draw_points = (data) => {
                    points_g.selectAll("circle").remove();
                    points_g.selectAll("circle").data(data.points).enter().append("circle")
                        .attr('cx', (d) => current_xScale(d.date))
                        .attr('cy', (d) => yScale(d.value))
                        .attr('r', 5)
                        .style("fill-opacity", .5)
                        .attr('class', 'extension-privacy-manager-svg-circle')
                        .attr("data-value", (d) => d.value)
                        .attr("data-date", (d) => d.date)
                        .attr("data-property-id", property_id)
                        .attr("data-data-type", data_type);
                    
                    // Keep showing which point is selected
                    const selected_date = document.getElementById('extension-privacy-manager-input-change-old-epoch').value;
                    if(selected_date != '' && document.getElementById('extension-privacy-manager-thing-options').style.display == 'block'){
                        points_g.selectAll("circle").filter((d) => String(d.date) == selected_date).style("fill", "magenta");
                    }
                    add_mouse_events();
                };


                const date_to_field = this.date_to_field; // inside the click function 'this' is the point

                // Points mouse events
                const add_mouse_events = () => points_g.selectAll("circle")
                    .on("mouseover", function(d) {
                        //console.log("point hover: ", this, d);
                        this.setAttribute('fill-opacity', 1);
                        this.setAttribute('r', 7);
                        
                        const cx = parseInt(this.getAttribute('cx'));
                        const cy = parseInt(this.getAttribute('cy'));
                        
                        if(cx > 40){ // && cy < 350
                            const hoverer = document.getElementById('extension-privacy-manager-sculptor-hoverer');
                            const hoverer_value = document.getElementById('extension-privacy-manager-sculptor-hoverer-value');
                            const value = parseFloat(this.getAttribute('data-value'));
                            hoverer_value.innerText = value.toFixed(2);
                            if(data_type == 'metricsBoolean' && value > 0 && value < 1){ // after pruning this is the share of the time that it was on
                                hoverer_value.innerText = parseFloat((value * 100).toFixed(2)) + '%';
                            }
                            hoverer.style.display = 'block';
                        
                            //hoverer.style.left = this.getAttribute('cx' ) + 'px';
                        
                            hoverer.style.width = 50 + cx + 'px';
                            hoverer.style.top = 20 + cy + 'px';
                        }
                        
                        
                        //hoverer.style.height = this.getAttribute('cy' ) + 'px';
                        
                    })
                    .on("mouseout", function(d) {
                        //console.log(this);
                        //console.log("point stop hover: ", this);
                        document.getElementById('extension-privacy-manager-sculptor-hoverer').style.display = 'none';
                        this.setAttribute('fill-opacity', .5);
                        this.setAttribute('r', 5);
                    })
                    .on("click", function(d) {
                        //console.log(this);
                        //console.log( this.getAttribute("data-date") );
                        //console.log( this.getAttribute("data-value") );
                        //console.log( this.getAttribute("data-property-id") );
                        //console.log( this.getAttribute("data-data-type") );

                        
                        
                        document.getElementById('extension-privacy-manager-thing-options').style.display = 'block';

                        // reset all circle to blue
                        d3.selectAll('.extension-privacy-manager-svg-circle')
                            .style('fill', 'black');

                        d3.select(this).style("fill", "magenta");

                        document.getElementById('extension-privacy-manager-input-change-old-epoch').value = this.getAttribute("data-date");

                        var select = new Date(Number(this.getAttribute("data-date")));
                        //console.log("selected point as date object = " + select);

                        console.log("select date object: ", select, ", month: ", select.getMonth());

                        document.getElementById('extension-privacy-manager-input-change-value').value = this.getAttribute("data-value");
                        document.getElementById('extension-privacy-manager-input-change-property-id').value = this.getAttribute("data-property-id");

                        document.getElementById('extension-privacy-manager-input-change-date').value = date_to_field(select);
                        document.getElementById('extension-privacy-manager-sculptor-delete-choice').value = 'delete-point'; // always start with the smallest choice
                        
                        window.scrollTo(0,document.body.scrollHeight);
                    })


                // Zooming. It's possible to zoom in until about five minutes fill the screen.
                var zoom = d3.zoom()
                    .scaleExtent([.5, Math.max(20, (log_data.last - log_data.first) / 300000)])
                    .extent([
                        [0, 0],
                        [width, height]
                    ])
                    .on("zoom", (event) => {
                        // Other addons may have loaded a newer version of D3 over this one, which provides the event in a different way
                        const transform = event && event.transform ? event.transform : d3.event.transform;
                        current_xScale = transform.rescaleX(xScale);
                        gX.call(xAxis.scale(current_xScale));
                        points_g.selectAll("circle").attr('cx', (d) => current_xScale(d.date));
                        this.sculptor_view = current_xScale.domain().map((date) => date.getTime());
                        
                        // Get the details of the visible period, once the zooming stops
                        if(log_data.points.length < log_data.total){
                            clearTimeout(this.sculptor_zoom_timeout);
                            this.sculptor_zoom_timeout = setTimeout(load_details, 300);
                        }
                    });

                let details_request = 0;
                const load_details = () => {
                    if(request != this.sculptor_request){return} // another log is being shown
                    details_request++;
                    const this_details_request = details_request;
                    const [start, end] = this.sculptor_view;
                    if(start <= log_data.first && end >= log_data.last){
                        draw_points(log_data);
                        return;
                    }
                    // Also get some points on both sides, for when the graph is moved a little
                    const extra = (end - start) / 4;
                    window.API.postJson(
                        `/extensions/${this.id}/api/get_property_data`, {
                            'property_id': property_id,
                            'data_type': data_type,
                            'start': Math.round(start - extra),
                            'end': Math.round(end + extra)
                        }
                    ).then((body) => {
                        if(request == this.sculptor_request && this_details_request == details_request && body['state'] == 'ok'){
                            draw_points(body['data']);
                        }
                    }).catch((e) => {
                        console.log("Privacy manager: error getting details: ", e);
                    });
                };

                draw_points(log_data);
                this.sculptor_view = [log_data.first, log_data.last];
                this.sculptor_log = {'id': String(property_id), 'data_type': data_type};
                svg.call(zoom).on('dblclick.zoom', null);
                
                document.getElementById('extension-privacy-manager-sculptor-zoom-in').onclick = () => svg.call(zoom.scaleBy, 3);
                document.getElementById('extension-privacy-manager-sculptor-zoom-out').onclick = () => svg.call(zoom.scaleBy, 1 / 3);
                document.getElementById('extension-privacy-manager-sculptor-zoom-reset').onclick = () => svg.call(zoom.transform, d3.zoomIdentity);
                
                // Go back to the period that was visible before a point was changed
                if(view != null && view[1] > log_data.first && view[0] < log_data.last){
                    const scale = width / (xScale(view[1]) - xScale(view[0]));
                    svg.call(zoom.transform, d3.zoomIdentity.scale(scale).translate(-xScale(view[0]), 0));
                }
            }
            catch(e){
                console.log("Error showing dataviz: ", e);
            }
        }





        thing_list_click(the_target) {
            if(this.debug){
                console.log("privacy manager debug: in thing_list_click. the_target: ", the_target);
            }
            
            if(typeof the_target == 'undefined'){
                console.error("thing_list_click: error, missing target");
                return;
            }
            const pre = document.getElementById('extension-privacy-manager-response-data');
            
            // Update CSS
            var remove_click_css_list = document.querySelectorAll('#extension-privacy-manager-thing-list > *');
            for (var i = 0, max = remove_click_css_list.length; i < max; i++) {
                this.removeClass(remove_click_css_list[i], "extension-privacy-manager-clicked");
            }
            this.addClass(the_target, "extension-privacy-manager-clicked");

            var target_property_id = the_target.getAttribute('data-property-id');
            var target_data_type = the_target.getAttribute('data-data-type');
            //console.log(target_data_type);
            document.getElementById('extension-privacy-manager-input-change-data-type').value = target_data_type; // Make sure this is always populated with the correct data type. Bit of a clumsy use of hidden fields, should improve later.
            //console.log(target_thing_id);
            
            document.getElementById('extension-privacy-manager-sculptor-title').innerText = the_target.innerText;
            document.getElementById("extension-privacy-manager-thing-display").scrollIntoView();
            //document.getElementById("extension-privacy-manager-thing-dataviz").innerHTML = '<div style="padding: 15rem 0; text-align:center"><div class="extension-privacy-manager-spinner"><div></div><div></div><div></div><div></div></div></div>';
            document.getElementById('extension-privacy-manager-input-change-old-epoch').value = '';
            this.load_thing_data(target_property_id, target_data_type);
        }





        //
        // SHOW
        //

        show() {
            if (this.content == '') {
                return;
            } else {
                this.view.innerHTML = this.content;
            }

            const pre = document.getElementById('extension-privacy-manager-response-data');

            // Beauty filters
            const quick_delete_button = document.getElementById('extension-privacy-manager-quick-delete-button');
            
            // Data sculptor
            const thing_list = document.getElementById('extension-privacy-manager-thing-list');
            const dataviz = document.getElementById('extension-privacy-manager-thing-dataviz');

            const tab_button_sculptor = document.getElementById('extension-privacy-manager-tab-button-sculptor');
            const tab_button_internal = document.getElementById('extension-privacy-manager-tab-button-internal-logs');
            const tab_button_things = document.getElementById('extension-privacy-manager-tab-button-things');
            const tab_button_quick = document.getElementById('extension-privacy-manager-tab-button-filters');
            const tab_button_print = document.getElementById('extension-privacy-manager-tab-button-print');
            const tab_button_help = document.getElementById('extension-privacy-manager-tab-button-help');

            const tab_sculptor = document.getElementById('extension-privacy-manager-tab-sculptor');
            const tab_internal = document.getElementById('extension-privacy-manager-tab-internal-logs');
            const tab_quick = document.getElementById('extension-privacy-manager-tab-filters');
            const tab_print = document.getElementById('extension-privacy-manager-tab-print');
            const tab_help = document.getElementById('extension-privacy-manager-tab-help');

            const button_change_point = document.getElementById('extension-privacy-manager-button-change-point');
            const button_create_point = document.getElementById('extension-privacy-manager-button-create-point');
            const input_change_value = document.getElementById('extension-privacy-manager-input-change-value');
            const input_change_property_id = document.getElementById('extension-privacy-manager-input-change-property-id');
            const input_change_data_type = document.getElementById('extension-privacy-manager-input-change-data-type');

            // Internal logs
            const internal_logs_auto_delete_checkbox = document.getElementById('extension-privacy-manager-delete-internal-logs-checkbox');
            
            // Print
            const bluetooth_scan_button = document.getElementById('extension-privacy-manager-start-bluetooth-scan-button');

            pre.innerText = "";
            
            // The print tab starts with the saved settings
            this.print_info = null;
            this.print_logs = [];
            this.print_settings_changed = false;
            this.print_busy = false;
            this.print_testing = false;
            
            this.log_titles = {};
            this.things_loaded = API.getThings().then(async (things) => {
                this.update_thing_titles(things);
                try{
                    this.update_log_titles(await window.API.getLogs());
                }
                catch(e){
                    console.log("Privacy manager: could not load logs: ", e);
                }
                return true;
            }).catch((e) => {
                console.log("Privacy manager: could not load things: ", e);
                return false;
            });

            
            // TABS
            document.getElementById('extension-privacy-manager-tab-buttons-container').addEventListener('click', (event) => {
                var active_tab = event.target.innerText.toLowerCase().replace(/\s/g , "-");
                if(event.target.classList[0] == "extension-privacy-manager-main-tab-button"){
                    if(active_tab == "?"){active_tab = "help";}
					if(active_tab == "sculpt"){active_tab = "sculptor";}
                    if(this.debug){
                        console.log("privacy manager debug: clicked on privay manager menu tab button: ", active_tab);
                    }
                    document.getElementById('extension-privacy-manager-content').className = 'extension-privacy-manager-active-tab-' + active_tab;
                }
            });
            

            // Print
            tab_button_things.addEventListener('click', (target) => {
                //this.scan_for_printer();
                this.generate_things_overview();
            });

            
            // Print
            tab_button_print.addEventListener('click', (target) => {
                //console.log("showing print tab and calling printer_init");
                //this.scan_for_printer();
                this.show_printer_state();
            });
            
            // Data sculptor tab
            tab_button_sculptor.addEventListener('click', () => {                
                this.init_data_sculptor();
            });
            
            
            // Print a period of the log that is shown in the data sculptor
            const print_period_el = document.getElementById('extension-privacy-manager-print-period');
            for(let i = 1; i <= 50; i++){
                document.getElementById('extension-privacy-manager-print-period-sheets').add(new Option(i, i));
            }
            document.getElementById('extension-privacy-manager-print-period-open').addEventListener('click', () => {
                this.open_print_period();
            });
            document.getElementById('extension-privacy-manager-print-period-close').addEventListener('click', () => {
                this.close_print_period();
            });
            document.getElementById('extension-privacy-manager-print-period-print').addEventListener('click', () => {
                this.print_period();
            });
            print_period_el.addEventListener('change', () => {
                this.update_print_period();
            });
            print_period_el.addEventListener('keydown', (event) => {
                if(event.key == 'Escape'){
                    this.close_print_period();
                }
            });
            
            
            // Internal logs tab
            tab_button_internal.addEventListener('click', () => {

                window.API.postJson(
                    `/extensions/${this.id}/api/internal_logs`, {
                        'action': 'get',
                        'filename': 'all'
                    }

                ).then((body) => {
                    //console.log(body);
                    //thing_list.innerText = body['data'];
                    this.show_internal_logs(body['data']);

                }).catch((e) => {
                    //pre.innerText = e.toString();
                    console.log("Privacy manager: error in tab-button0internal click api call:", e);
                });

            });
            
            
            // BEAUTY FILTERS
            
            // Quick delete button
            quick_delete_button.addEventListener('click', async () => {
                const duration_el = document.getElementById("extension-privacy-manager-quick-delete-time-dropdown");
                const duration = duration_el.value;
                //console.log("quick delete button pressed. duration: " + duration);
                const sure = await this.confirm({
                    'text': 'This deletes the data of all logs for the past ' + duration_el.selectedOptions[0].text.trim() + '.',
                    'yes': 'Yes, delete',
                    'permanent': true
                });
                if(!sure){
                    return;
                }

                window.API.postJson(
                    `/extensions/${this.id}/api/ajax`, {
                        'action': 'quick_delete',
                        'duration': duration
                    }

                ).then((body) => {
                    if(body['state'] != 'ok'){
                        this.show_message('Not all log data could be deleted. Please try again.');
                    }
                    //thing_list.innerText = body['data'];
                    //this.show_internal_logs(body['data']);

                }).catch((e) => {
                    //pre.innerText = e.toString();
                    console.log("Privacy manager: error in quick delete response: ", e);
                    this.show_message('The log data could not be deleted.');
                });

            });
            
            
            
            // Pruning
            document.getElementById('extension-privacy-manager-prune-check-button').addEventListener('click', () => {
                document.getElementById('extension-privacy-manager-prune-check-button').style.display = 'none';
                document.getElementById('extension-privacy-manager-prune-status').innerText = 'Looking at your data';
                this.prune('check');
            });
            document.getElementById('extension-privacy-manager-prune-button').addEventListener('click', async () => {
                const selection = this.get_prune_selection();
                const removed = selection.reduce((total, log) => total + log.before - log.after, 0);
                const sure = await this.confirm({
                    'text': 'The old data of ' + (selection.length == 1 ? 'this log' : 'these ' + selection.length + ' logs') + ' will be replaced with averages. This removes ' + removed.toLocaleString() + ' data points.',
                    'list': selection.map((log) => log.title),
                    'yes': 'Yes, simplify',
                    'permanent': true
                });
                if(sure){
                    this.prune('prune', selection.map((log) => log.id));
                }
            });
            for(const [name, checked] of [['all', true], ['none', false]]){
                document.getElementById('extension-privacy-manager-prune-select-' + name).addEventListener('click', () => {
                    for(const log of this.prune_logs || []){
                        log.checkbox.checked = checked;
                    }
                    this.update_prune_total();
                });
            }
            document.getElementById('extension-privacy-manager-prune-logs').addEventListener('change', () => {
                this.update_prune_total();
            });
            
            // If pruning was started earlier, then show how it's going
            this.prune_logs = null;
            this.prune_busy = '';
            this.prune('state');
            
            
            // PRINT BUTTONS
            
            bluetooth_scan_button.addEventListener('click', (target) => {
                //console.log("Bluetooth printer scan button clicked");
                this.scan_for_printer();
            });
            
            // printer test button
            document.getElementById('extension-privacy-manager-print-test-button').addEventListener('click', (target) => {
                //console.log("printer test button clicked");
                
                document.getElementById('extension-privacy-manager-printer-connected').innerText = '?';
                
                document.getElementById('extension-privacy-manager-print-test-button').style.display = 'none';
                document.getElementById('extension-privacy-manager-print-test-progress').style.display = 'block';
                window.API.postJson(
                    `/extensions/${this.id}/api/print_test` //,{'printer_log':printer_log, 'printer_interval':printer_interval}

                ).then((body) => {
                    //console.log(body);
                    if(body.printer_connected == false){
                        this.show_message('Could not connect to the printer. Try turning it off and on again.');
                    }
                    else if(this.debug){
                        console.log("Printer connection test was succesful");
                    }
                    
                    if(typeof body.printer_connected != 'undefined'){
                        this.show_printer_connection_state(body.printer_connected);
                    }
                    
                    document.getElementById('extension-privacy-manager-print-test-progress').style.display = 'none';
                    document.getElementById('extension-privacy-manager-print-test-button').style.display = 'block';
                }).catch((e) => {
                    console.log("Privacy manager: error in print test: ", e);
                    document.getElementById('extension-privacy-manager-print-test-progress').style.display = 'none';
                    document.getElementById('extension-privacy-manager-print-test-button').style.display = 'block';
                    this.show_printer_connection_state(false);
                });
            });
            
            
            // Forget printer button
            document.getElementById('extension-privacy-manager-forget-printer-button').addEventListener('click', (target) => {
                //console.log("printer forget button clicked");
                document.getElementById('extension-privacy-manager-forget-printer-button').style.display = 'none';
                
                
                window.API.postJson(
                    `/extensions/${this.id}/api/forget_printer` //,{'printer_log':printer_log, 'printer_interval':printer_interval}
                ).then((body) => {
                    if(this.debug){
                        console.log("Privacy manager: forget printer response: ", body);
                    }
                    
                    document.getElementById('extension-privacy-manager-print-test-button').style.display = 'none';
                    document.getElementById('extension-privacy-manager-printer-connected').innerText = "";
                    document.getElementById('extension-privacy-manager-printer-list-name').innerText = "";
                    document.getElementById('extension-privacy-manager-printer-list-mac').innerText = "";
                    this.show_printer_state();
                }).catch((e) => {
                    console.log("Privacy manager: error in forget printer response: ", e);
                    document.getElementById('extension-privacy-manager-forget-printer-button').style.display = 'block';
                });
            });
            
            
            
            // Printing of logs
            document.getElementById('extension-privacy-manager-print-now-button').addEventListener('click', () => {
                this.print_now();
            });
            document.getElementById('extension-privacy-manager-print-test-page-button').addEventListener('click', () => {
                this.start_print('print_test_page');
            });
            document.getElementById('extension-privacy-manager-print-preview-button').addEventListener('click', () => {
                this.show_print_preview();
            });
            for(const name of ['start', 'end']){
                for(let hour = 0; hour < 24; hour++){
                    document.getElementById('extension-privacy-manager-print-quiet-' + name).add(new Option(String(hour).padStart(2, '0') + ':00', hour));
                }
            }
            document.getElementById('extension-privacy-manager-print-quiet').addEventListener('change', () => {
                this.print_setting_changed(document.getElementById('extension-privacy-manager-print-quiet').querySelector('.extension-privacy-manager-print-options'));
            });
            document.getElementById('extension-privacy-manager-print-printer').addEventListener('change', (event) => {
                this.print_setting_changed(event.target.parentElement, event.target);
            });
            
            
            
            // Print icon
            document.getElementById('extension-privacy-manager-printable-icons-list').addEventListener('click', async (event) => {
                //console.log("print icon button clicked");
                const filename = event.target.getAttribute('data-filename');
                if(filename && await this.confirm({'text': 'This prints the icon.', 'yes': 'Print'})){
                    
                    //console.log("filename: ", filename);
                    
                    window.API.postJson(
                        `/extensions/${this.id}/api/print_image`, //,{'printer_log':printer_log, 'printer_interval':printer_interval}
                            {'filename':filename}
                    ).then((body) => {
                        //console.log(body);
                        
                        if(body.state == 'error'){
                            this.show_message('The icon could not be printed.');
                        }
                        else{
                            //console.log("image was sent to printer");
                        }
                        
                    }).catch((e) => {
                        console.log("Privacy manager: error in print icon: ", e);
                        this.show_message('The icon could not be printed, because there is no connection to the controller.');
                    });
                }
                
            });
            
            
            
            
            
            
            //
            //  DATA SCULPTOR BUTTONS
            //
            


            // CHANGE POINT
            button_change_point.addEventListener('click', () => {
                //console.log("Changing point");
                //console.log(input_change_date.value);
                this.change_handler("change");
            });


            // CREATE POINT
            button_create_point.addEventListener('click', () => {
                //console.log("Creating a new point");
                this.change_handler("create");
            });


            // DELETE POINT(S)
            document.getElementById('extension-privacy-manager-button-delete').addEventListener('click', () => {
                this.delete_handler(document.getElementById('extension-privacy-manager-sculptor-delete-choice').value);
            });


            // Get initial data
            
            window.API.postJson(
                `/extensions/${this.id}/api/init` //,{'init':1}

            ).then((body) => {
                if(this.debug){
                    console.log("Privacy manager debug: init data: ", body);
                }
                
                //thing_list.innerText = body['data'];
                //this.create_sculptor_thing_list(body['logs']);
                
                
                
                
                if(typeof body.debug != 'undefined'){
                    this.debug = body.debug;
                    if(body.debug){
                        if(document.getElementById('extension-privacy-manager-debug-warning') != null){
                            document.getElementById('extension-privacy-manager-debug-warning').style.display = 'block';
                        }
                        console.log("privacy manager init response: ", body);
                    }
                }
                
                 if(typeof body.persistent != 'undefined'){
                     this.persistent = body['persistent'];
                     
                     if(typeof body['persistent']['duration'] != 'undefined'){
                         //console.log("setting dropdown to duration: ", body['persistent']['duration']);
                         if(document.getElementById('extension-privacy-manager-quick-delete-time-dropdown') != null){
                             document.getElementById('extension-privacy-manager-quick-delete-time-dropdown').value = body['persistent']['duration'];
                         }
                         
                     }
                     
                 }
                
                if(typeof body.internal_logs_auto_delete != 'undefined'){
                    //console.log("setting auto-delete internal logs preference to: " + body.internal_logs_auto_delete);
                    //console.log(internal_logs_auto_delete_checkbox.checked);
                    internal_logs_auto_delete_checkbox.checked = Boolean(body.internal_logs_auto_delete);
                    
                    internal_logs_auto_delete_checkbox.addEventListener('change', (event) => {
                        //console.log("changed delete internal logs checkbox state");
                        this.internal_logs_auto_delete(event.target.checked);
                    });
                }
                

            }).catch((e) => {
                console.log("Privacy manager: error in show call to api/init: ", e);
            });
            

            // Generate initial things overview
            this.generate_things_overview();



            // DELETE ALL INTERNAL LOGS BUTTON
            document.getElementById('extension-privacy-manager-button-delete-all-logs').addEventListener('click', () => {
                //console.log("clicked delete all internal logs");
                this.delete_internal_logs("all");
            });
            
            

        }



		hide(){
			//console.log("in hide");
			//clearInterval(window.zigbee2mqtt_interval);
			//this.view.innerHTML = "";
            
			try{
                if(document.getElementById('extension-privacy-manager-menu-item').classList.contains('selected') == false){
                    this.view.innerHTML = "";
                }
			}
            catch(e){
                console.log("Privacy manager addon: error in hide(): ", e);
            }
            
		}





        //
        //  DATA SCULPTOR
        //


        init_data_sculptor(){
            //console.log("in init_data_sculptor");
            window.API.postJson(
                `/extensions/${this.id}/api/sculptor_init` //,{'init':1}

            ).then(async (body) => {
                if(this.debug){
                    console.log("Data sculptor init response: ", body);
                }
                //thing_list.innerText = body['data'];
                const things_loaded = await this.things_loaded; // the names of things are needed first
                this.create_sculptor_thing_list(body['logs'], things_loaded);

            }).catch((e) => {
                //pre.innerText = e.toString();
                //console.log("Privacy manager: error in show function");
                console.log(e.toString());
            });
            
        }



        // Turns a date into what the date and time field needs, which is local time without milliseconds
        date_to_field(date) {
            const two = (number) => String(number).padStart(2, '0');
            return String(date.getFullYear()).padStart(4, '0') + '-' + two(date.getMonth() + 1) + '-' + two(date.getDate())
                + 'T' + two(date.getHours()) + ':' + two(date.getMinutes()) + ':' + two(date.getSeconds());
        }


        // Returns the timestamp in the date and time field, or null if the date is incomplete or doesn't exist
        get_new_date() {
            let field = document.getElementById('extension-privacy-manager-input-change-date').value; // empty if the date is incomplete or doesn't exist
            if(field.length == 16){
                field += ':00'; // browsers may leave out the seconds if they are zero
            }
            const new_date = new Date(field);
            if(field == '' || isNaN(new_date)){
                return null;
            }
            
            // The field doesn't have the milliseconds of the point, so those are taken from the selected point.
            const old_date_stamp = document.getElementById('extension-privacy-manager-input-change-old-epoch').value;
            if(old_date_stamp != ''){
                const old_date = new Date(Number(old_date_stamp));
                if(this.date_to_field(old_date) == field.substring(0, 19)){
                    return Number(old_date_stamp); // Not changed. This also keeps the right hour when the clock goes back, as that hour exists twice.
                }
                new_date.setMilliseconds(old_date.getMilliseconds());
            }
            return new_date.valueOf();
        }


        show_sculptor_error(message) {
            const message_el = document.getElementById('extension-privacy-manager-sculptor-delete-failed-message');
            message_el.innerText = message;
            message_el.style.display = 'block';
            clearTimeout(this.sculptor_error_timeout);
            this.sculptor_error_timeout = setTimeout(() => {
                message_el.style.display = 'none';
            }, 4000);
        }


        change_handler(action) {
            var input_change_value = document.getElementById('extension-privacy-manager-input-change-value').value;
            var updating_property_id = document.getElementById('extension-privacy-manager-input-change-property-id').value;
            var updating_data_type = document.getElementById('extension-privacy-manager-input-change-data-type').value;
            var old_date_stamp = document.getElementById('extension-privacy-manager-input-change-old-epoch').value;
            var new_date_stamp = this.get_new_date();
            /*
			console.log("____action = " + action);
            console.log("property = " + updating_property_id);
			console.log("of type = " + updating_data_type);
            console.log("old_date_stamp = " + old_date_stamp);
			console.log("new_date_stamp = " + new_date_stamp);
			*/

            if (new_date_stamp === null) {
                this.show_sculptor_error("Please select a valid date");
                return
            }

            if (action == "create" && old_date_stamp == new_date_stamp) {
                //console.log("Shouldn't make a new point at the same date as the old one.")
                this.show_sculptor_error("Please change the date of the new point");
                return
            }

            window.API.postJson(
                `/extensions/${this.id}/api/point_change_value`, {
                    'action': action,
                    'property_id': updating_property_id,
                    'data_type': updating_data_type,
                    'new_value': input_change_value,
                    'old_date': old_date_stamp,
                    'new_date': new_date_stamp,
                }
            ).then((body) => {
                //thing_list.innerText = body['data'];
                //console.log(body);  
                if(body['state'] != 'ok'){
                    throw new Error(body['data']);
                }
                document.getElementById('extension-privacy-manager-input-change-old-epoch').value = new_date_stamp; // Move new timestamp into "old timestamp" role, in case the user wants to change it again immediately.
                this.load_thing_data(updating_property_id, updating_data_type, this.sculptor_view);

            }).catch((e) => {
                console.log("Privacy manager: error in change handler: ", e);
                this.show_sculptor_error("Something went wrong");
            });
        }



        async delete_handler(action) {
            if(this.debug){
                console.log("Deleting point(s). Action:", action);
            }
            /*
			console.log("Deleting point(s). Action:");
			console.log(action);
            //console.log(input_change_date.value);
			
			console.log("min-time: " + this.min_time);
			console.log("min-time: " + this.max_time);
			*/
            //const pre = document.getElementById('extension-privacy-manager-response-data');
            const options_pane = document.getElementById('extension-privacy-manager-thing-options');
            //const input_change_value = document.getElementById('extension-privacy-manager-input-change-value');

            var updating_data_type = document.getElementById('extension-privacy-manager-input-change-data-type').value;
            var updating_property_id = document.getElementById('extension-privacy-manager-input-change-property-id').value;

            const value = document.getElementById('extension-privacy-manager-input-change-value').value;

            // In the future users could delete a selection

            const selected_point_date = document.getElementById('extension-privacy-manager-input-change-old-epoch').value;
            if (selected_point_date == "") {
                // Without a selected point there is no safe range to delete
                this.show_sculptor_error("Please select a point first");
                return
            }
            if (action == "delete-point") {
                var start_date_stamp = selected_point_date
                var end_date_stamp = selected_point_date;
            } else if (action == "delete-before") {
                var start_date_stamp = this.min_time.getTime(); //toUTCString();
                var end_date_stamp = selected_point_date;
            } else if (action == "delete-after") {
                var start_date_stamp = selected_point_date
                var end_date_stamp = this.max_time.getTime(); //.toUTCString();
            }
            
            if(this.debug){
    			console.log("____action = " + action);
                console.log("property = " + updating_property_id);
    			console.log("of type = " + updating_data_type);
                console.log("end_date_stamp = " + end_date_stamp);
                console.log("start_date_stamp = " + start_date_stamp);
                console.log("value = " + value);
            }

            // Without a number it is not clear what should be deleted
            if((action == 'delete-below' || action == 'delete-above') && (value.trim() == '' || !Number.isFinite(Number(value)))){
                this.show_message('The value must be a number, such as 20.5. Nothing was deleted.');
                return;
            }
            
            const log_title = document.getElementById('extension-privacy-manager-sculptor-title').innerText;
            const moment = new Date(Number(selected_point_date)).toLocaleString([], {'dateStyle':'medium', 'timeStyle':'medium'});
            const text = {
                'delete-before': 'This deletes the selected point, of ' + moment + ', and everything before it from this log:',
                'delete-after': 'This deletes the selected point, of ' + moment + ', and everything after it from this log:',
                'delete-below': 'This deletes all points with a value lower than ' + value + ' from this log:',
                'delete-above': 'This deletes all points with a value higher than ' + value + ' from this log:'
            }[action];
            // A single point is deleted right away
            if(action != 'delete-point'){
                const sure = await this.confirm({
                    'text': 'Points that you do not see in the graph are deleted too. ' + text,
                    'list': [log_title],
                    'yes': 'Delete',
                    'permanent': true
                });
                if(!sure){
                    return;
                }
            }
            const delete_button = document.getElementById('extension-privacy-manager-button-delete');
            delete_button.disabled = true; // a double click should not delete twice
            options_pane.style.opacity = .5;


            window.API.postJson(
                `/extensions/${this.id}/api/point_delete`, {
                    'action': action,
                    'property_id': updating_property_id,
                    'data_type': updating_data_type,
                    'start_date': start_date_stamp,
                    'end_date': end_date_stamp,
                    'value': value
                }
            ).then((body) => {
                options_pane.style.opacity = 1;
                if(this.debug){
                    console.log("Delete response: ", body['data']);
                }
                if(body['state'] != 'ok'){
                    throw new Error(body['data']);
                }

                // The selected point is gone, so hide its options until another point is selected
                options_pane.style.display = 'none';
                document.getElementById('extension-privacy-manager-input-change-old-epoch').value = "";
                document.getElementById('extension-privacy-manager-input-change-value').value = "";
                document.getElementById('extension-privacy-manager-sculptor-delete-choice').value = 'delete-point';

                // Update the dataviz
                this.load_thing_data(updating_property_id, updating_data_type, this.sculptor_view);

            }).catch((e) => {
                console.log("Privacy manager: error in deletion handler: ", e);
                options_pane.style.opacity = 1;
                this.show_sculptor_error(String(e).includes('No matching point') ? "There were no points to delete" : "Something went wrong");
            }).finally(() => {
                delete_button.disabled = false;
            });

        } // End of button delete point add listener




        //
        //  CONFIRMATION
        //

        // Asks if the user is sure, and waits for the answer. Escape is a no. If permanent is true, then it warns that it can't be undone.
        confirm({text, list=[], yes, permanent=false}){
            const get = (name) => document.getElementById('extension-privacy-manager-confirm' + name);
            get('-text').innerText = text;
            get('-list').innerText = '';
            for(const name of list){
                const item_el = document.createElement('li');
                item_el.innerText = name;
                get('-list').append(item_el);
            }
            get('-list').style.display = list.length ? 'block' : 'none';
            get('-warning').style.display = permanent ? 'block' : 'none';
            get('-yes').innerText = yes;
            get('-yes').classList.toggle('extension-privacy-manager-permanent', permanent);
            return new Promise((resolve) => {
                get('-yes').onclick = () => {
                    resolve(true);
                    get('').close();
                };
                get('-no').onclick = () => {
                    resolve(false);
                    get('').close();
                };
                get('').onclose = () => {
                    // Browsers may report that it closed after it was already opened again. That is not an answer to the new question.
                    if(!get('').open){
                        resolve(false); // does nothing if it was already answered
                    }
                };
                get('').showModal(); // the rest of the page can't be used until this is closed
            });
        }



        // Shows a message with an OK button. It has its own overlay, since it may appear while a question is still open.
        show_message(text){
            const message_el = document.getElementById('extension-privacy-manager-message');
            if(message_el == null || document.getElementById('extension-privacy-manager-content').offsetParent == null){
                console.log("Privacy manager: message: ", text);
                return; // the addon's page is no longer shown
            }
            document.getElementById('extension-privacy-manager-message-text').innerText = text;
            document.getElementById('extension-privacy-manager-message-ok').onclick = () => {
                message_el.close();
            };
            if(!message_el.open){
                message_el.showModal();
            }
        }




        //
        //  PRUNING
        //

        // Starts checking or pruning, and then keeps asking how it's going until it's done
        prune(action, log_ids=[]) {
            clearTimeout(this.prune_timeout);
            window.API.postJson(
                `/extensions/${this.id}/api/prune`, {
                    'action': action,
                    'log_ids': log_ids
                }
            ).then(async (body) => {
                const things_loaded = await this.things_loaded; // the names of things are needed first
                if(document.getElementById('extension-privacy-manager-prune-status') == null){return} // the page was closed
                if(action == 'state' && !this.prune_busy){
                    body['prune'].logs = null; // the page was just opened. An earlier analysis may be outdated, so start with the analyze button again
                }
                this.show_prune_state(body['prune'], body['message'], things_loaded);
                if(body['prune'].busy){
                    this.prune_timeout = setTimeout(() => {this.prune('state')}, 1000);
                }
            }).catch((e) => {
                console.log("Privacy manager: error while pruning: ", e);
                const status_el = document.getElementById('extension-privacy-manager-prune-status');
                if(status_el != null && action != 'state'){
                    status_el.innerText = 'Could not start. Please try again.';
                    this.show_prune_check_button();
                }
                else if(status_el != null && this.prune_busy){ // pruning continues on the controller, even if the connection is lost for a moment
                    this.prune_timeout = setTimeout(() => {this.prune('state')}, 5000);
                }
            });
        }


        show_prune_state(state, problem, things_loaded) {
            this.prune_busy = state.busy;
            const status_el = document.getElementById('extension-privacy-manager-prune-status');
            const logs_el = document.getElementById('extension-privacy-manager-prune-logs');
            const percentage = Math.round(state.progress * 100) + '%';
            if(state.busy == 'check'){
                status_el.innerText = 'Looking at your data: ' + percentage;
            }
            else if(state.busy == 'prune'){
                status_el.innerText = 'Simplifying: ' + percentage + '. You can leave this page, it will continue.';
            }
            else{
                status_el.innerText = problem || state.error || state.message;
            }
            // Show what pruning would do
            this.prune_logs = state.busy ? null : state.logs;
            logs_el.innerText = '';
            if(this.prune_logs != null){
                for(const log of this.prune_logs){
                    log.title = this.get_log_title(log.id, log.name, things_loaded);
                }
                this.prune_logs.sort((a, b) => (b.before - b.after) - (a.before - a.after)); // largest effect first
                for(const log of this.prune_logs){
                    const label = document.createElement('label');
                    label.className = 'extension-privacy-manager-print-row extension-privacy-manager-print-log';
                    log.checkbox = document.createElement('input');
                    log.checkbox.type = 'checkbox';
                    log.checkbox.checked = log.data_type == 'metricsNumber'; // for something that is on or off more is lost, and Candle's own logs page can't show the averages
                    const title_el = document.createElement('span');
                    title_el.className = 'extension-privacy-manager-print-log-title';
                    title_el.innerText = log.title + (log.data_type == 'metricsBoolean' ? ' (on/off)' : '');
                    const effect_el = document.createElement('span');
                    effect_el.innerText = log.before.toLocaleString() + ' \u2192 ' + log.after.toLocaleString() + ' points';
                    label.append(log.checkbox, title_el, effect_el);
                    logs_el.append(label);
                }
                if(this.prune_logs.length == 0 && !status_el.innerText){
                    status_el.innerText = 'There is nothing to simplify. No log has enough data from over a month ago.';
                }
            }
            this.update_prune_total();
            this.show_prune_check_button();
        }


        // The analyze button is only useful if nothing is going on, and there are no logs to choose from
        show_prune_check_button() {
            const has_logs = this.prune_logs != null && this.prune_logs.length > 0;
            document.getElementById('extension-privacy-manager-prune-check-button').style.display = this.prune_busy || has_logs ? 'none' : 'block';
        }


        get_prune_selection() {
            return (this.prune_logs || []).filter((log) => log.checkbox.checked);
        }


        update_prune_total() {
            const has_logs = this.prune_logs != null && this.prune_logs.length > 0;
            const selection = this.get_prune_selection();
            document.getElementById('extension-privacy-manager-prune-result').style.display = has_logs ? 'block' : 'none';
            document.getElementById('extension-privacy-manager-prune-button').disabled = selection.length == 0;
            const removed = selection.reduce((total, log) => total + log.before - log.after, 0);
            document.getElementById('extension-privacy-manager-prune-total').innerText = 'This removes ' + removed.toLocaleString() + ' data points.';
        }




        //
        //  INTERNAL LOGS
        //


        show_internal_logs(file_list) {
            if(this.debug){
                console.log("privacy manager debug: in show_internal_logs. File list: ", file_list);
            }
            try{
                const pre = document.getElementById('extension-privacy-manager-response-data');
                const logs_list = document.getElementById('extension-privacy-manager-logs-list');

                file_list.sort();
                //console.log(file_list)

                logs_list.innerHTML = "";

                for (var key in file_list) {

                    var this_object = this;

                    var node = document.createElement("LI"); // Create a <li> node
                    node.setAttribute("class", "extension-privacy-manager-deletable_item");
                    node.setAttribute("data-filename", file_list[key]);

                    var textnode = document.createTextNode(file_list[key]); // Create a text node
                    node.onclick = function() {
                        //this_object.delete_internal_logs( file_list[key] )
                        this_object.delete_internal_logs(this.getAttribute("data-filename"));
                    };
                    node.appendChild(textnode);

                    logs_list.appendChild(node);
                }
                pre.innerText = "";
            }
            catch(e){
                console.log("Error in show_internal_logs: ", e);
            }
        }



        delete_internal_logs(filename) {
            //console.log("Deleting log files. filename:");
            //console.log(filename);

            const pre = document.getElementById('extension-privacy-manager-response-data');
            const logs_list = document.getElementById('extension-privacy-manager-logs-list');

            window.API.postJson(
                `/extensions/${this.id}/api/internal_logs`, {
                    'action': 'delete',
                    'filename': filename
                }

            ).then((body) => {
                //console.log(body);
                this.show_internal_logs(body['data']);

            }).catch((e) => {
                console.log("Privacy manager: error in internal log deletion handler: ", e);
                pre.innerText = e.toString();
            });

        } // End of button delete point add listener



        internal_logs_auto_delete(choice) {
            //console.log("Deleting log files. filename:");
            //console.log(filename);

            //const choice = document.getElementById('extension-privacy-manager-delete-internal-logs-checkbox').checked;
            //console.log("choice:" + choice);

            window.API.postJson(
                `/extensions/${this.id}/api/internal_logs`, {
                    'action': 'auto-delete',
                    'internal_logs_auto_delete': choice
                }

            ).then((body) => {
                //console.log("choice set: ", body);
                //this.show_internal_logs(body['data']);

            }).catch((e) => {
                console.log("Privacy manager: error in internal log automatic deletion change handler");
            });

        } // End of button delete point add listener




        //
        //  BLUETOOTH PRINTER
        //

        scan_for_printer(){
            if(this.debug){
                console.log("scan_for_printer was called. Calling API for /printer_scan");
            }
            const scan_result_el = document.getElementById('extension-privacy-manager-print-scan-result');
            scan_result_el.style.display = 'none';
            document.getElementById('extension-privacy-manager-print-busy-scanning').style.display = 'block';
            document.getElementById('extension-privacy-manager-start-bluetooth-scan-button').style.display = 'none';
            
            window.API.postJson(
                `/extensions/${this.id}/api/printer_scan` //,{'init':1}

            ).then((body) => {
                if(body.found === false){
                    scan_result_el.innerText = 'No PeriPage printer was found. Make sure it is turned on, close to the controller, and not connected to a phone. Then scan again.';
                    scan_result_el.style.display = '';
                }
                if(body['persistent']['printer_mac'] != ""){
                    document.getElementById('extension-privacy-manager-printer-list-name').innerText = body['persistent']['printer_name'];
                    document.getElementById('extension-privacy-manager-printer-list-mac').innerText = body['persistent']['printer_mac'];
                    document.getElementById('extension-privacy-manager-print-test-button').style.display = 'block';
                    document.getElementById('extension-privacy-manager-forget-printer-button').style.display = 'block';
                    this.show_printer_state();
                }
                
                
                //thing_list.innerText = body['data'];
                //this.create_sculptor_thing_list(body['logs']);
                //this.create_printer_ui(body, true);
                document.getElementById('extension-privacy-manager-print-busy-scanning').style.display = 'none';
                document.getElementById('extension-privacy-manager-start-bluetooth-scan-button').style.display = 'block';
                

            }).catch((e) => {
                //pre.innerText = e.toString();
                console.log("Privacy manager: error in show function: ", e);
                scan_result_el.innerText = 'The Bluetooth scan failed. Please try again.';
                scan_result_el.style.display = '';
                document.getElementById('extension-privacy-manager-print-busy-scanning').style.display = 'none';
                document.getElementById('extension-privacy-manager-start-bluetooth-scan-button').style.display = 'block';
            });
        }


        /*
        wait_for_printer_state(){
            console.log("setting timeout to call show_printer_state in 10 seconds");
            //window.setTimeout(this.show_printer_state, 10000);
        }
        */
        show_printer_connection_state(connected){
            if(connected){
                document.getElementById('extension-privacy-manager-printer-connected').innerHTML = "⇄";
                document.getElementById('extension-privacy-manager-printer-connected').style.background = "green";
                document.getElementById('extension-privacy-manager-view').classList.add('extension-privacy-manager-printer-connected');
            }
            else{
                document.getElementById('extension-privacy-manager-printer-connected').innerHTML = "?";
                document.getElementById('extension-privacy-manager-printer-connected').style.background = "red";
                document.getElementById('extension-privacy-manager-view').classList.remove('extension-privacy-manager-printer-connected');
            }
        }

        // Loads everything on the print tab. Changes that haven't been saved yet are kept.
        show_printer_state(){
            const unsaved = this.print_settings_changed ? this.get_print_settings() : null;
            
            Promise.resolve(this.print_saving).then(() => Promise.all([
                window.API.postJson(`/extensions/${this.id}/api/print_init`),
                window.API.getLogs(),
                window.API.getThings()
            ])).then(([body, logs, things]) => {
                if(body.state != 'ok'){
                    throw new Error(body.message);
                }
                this.print_info = body;
                
                // Bluetooth printer
                document.getElementById('extension-privacy-manager-start-bluetooth-scan-button').style.display = body.scanning ? 'none' : 'block';
                document.getElementById('extension-privacy-manager-printer-list-name').innerText = body['persistent']['printer_name'];
                document.getElementById('extension-privacy-manager-printer-list-mac').innerText = body['persistent']['printer_mac'];
                const has_peripage = body['persistent']['printer_mac'] != "";
                document.getElementById('extension-privacy-manager-printer-list').style.display = has_peripage ? '' : 'none';
                if(has_peripage){
                    document.getElementById('extension-privacy-manager-print-test-button').style.display = 'block';
                    document.getElementById('extension-privacy-manager-forget-printer-button').style.display = 'block';
                    this.show_printer_connection_state(body.printer_connected);
                }
                
                // All printers
                const selected_printer = unsaved ? unsaved.printer : body.print.printer;
                const printer_dropdown = document.getElementById('extension-privacy-manager-print-printer');
                printer_dropdown.innerHTML = '';
                printer_dropdown.add(new Option('No printer selected', ''));
                for(const printer of body.printers){
                    if(printer.duplicate && 'cups:' + printer.name != selected_printer){
                        continue; // the same printer is also in the list with a driver
                    }
                    const option = new Option(printer.title + (printer.raw ? ' (no driver, can not be used)' : ''), 'cups:' + printer.name);
                    option.disabled = printer.raw;
                    printer_dropdown.add(option);
                }
                const peripage_option = new Option('PeriPage Bluetooth printer' + (has_peripage ? '' : ' (not set up yet)'), 'peripage');
                printer_dropdown.add(peripage_option);
                if(selected_printer.startsWith('cups:') && !body.printers.some((printer) => 'cups:' + printer.name == selected_printer)){
                    printer_dropdown.add(new Option(selected_printer.substring(5) + ' (not found, is it turned on?)', selected_printer));
                }
                printer_dropdown.value = selected_printer;
                
                // Quiet hours
                const quiet = unsaved ? unsaved.quiet : body.print.quiet;
                document.getElementById('extension-privacy-manager-print-quiet-enabled').checked = quiet.enabled;
                document.getElementById('extension-privacy-manager-print-quiet-start').value = quiet.start;
                document.getElementById('extension-privacy-manager-print-quiet-end').value = quiet.end;
                
                // Logs. The names and units come from the things, and the backend knows what kind of data was recorded.
                const saved = unsaved ? unsaved.logs : body.print.print_logs;
                const details = {};
                for(const log of body.logs){
                    details[log.id] = log;
                }
                const things_by_id = {};
                for(const thing of Object.values(things)){
                    things_by_id[thing.href.substr(thing.href.lastIndexOf('/') + 1)] = thing;
                }
                this.update_thing_titles(things);
                this.update_log_titles(logs);
                this.print_logs = [];
                for(const log of logs){
                    const id = String(log.id);
                    if(typeof details[id] == 'undefined' || typeof log.property == 'undefined'){
                        continue;
                    }
                    const thing = things_by_id[log.thing];
                    const property = thing && thing.properties ? thing.properties[log.property] : null;
                    this.print_logs.push({
                        'id': id,
                        'title': this.log_titles[id],
                        'unit': this.get_short_unit(property ? property.unit : ''),
                        'max_age': details[id].max_age,
                        'data_type': details[id].data_type,
                        'settings': saved[id]
                    });
                }
                this.print_logs.sort((a, b) => (b.settings ? 1 : 0) - (a.settings ? 1 : 0) || a.title.localeCompare(b.title));
                this.generate_print_logs_list();
                this.show_print_status(body.print);
                if(this.print_settings_changed){
                    this.save_print_settings(); // for example because the Bluetooth printer has now been found
                }
                
            }).catch((e) => {
                console.log("Privacy manager: error in show_printer_state function", e);
                const list_el = document.getElementById('extension-privacy-manager-print-logs');
                if(list_el){
                    list_el.innerText = 'Could not load the logs. ' + (e && e.message ? e.message : '');
                }
            });
        }


        get_short_unit(unit){
            const units = {'degree celsius':'\u00b0C', 'degree fahrenheit':'\u00b0F', 'percent':'%', 'watt':'W', 'volt':'V', 'ampere':'A', 'hertz':'Hz', 'hectopascal':'hPa', 'lux':'lx', 'kelvin':'K'};
            return units[String(unit || '').toLowerCase()] || unit || '';
        }


        generate_print_logs_list(){
            const list_el = document.getElementById('extension-privacy-manager-print-logs');
            list_el.innerText = this.print_logs.length ? '' : 'Nothing is being logged at the moment.';
            
            const intervals = {
                'none': 'Do not print',
                '15min': 'Every 15 minutes',
                '1h': 'Every hour',
                '2h': 'Every 2 hours',
                '4h': 'Every 4 hours',
                '6h': 'Every 6 hours',
                '12h': 'Every 12 hours',
                '1d': 'Every day',
                '2d': 'Every 2 days',
                '1w': 'Every week',
                '2w': 'Every 2 weeks',
                '1m': 'Every month'
            };
            
            const make_dropdown = (name, label, options, value) => {
                const select = document.createElement('select');
                select.className = 'localization-select';
                select.dataset.setting = name;
                select.setAttribute('aria-label', label);
                for(const [key, text] of options){
                    select.add(new Option(text, key));
                }
                select.value = value;
                return select;
            };
            const make_label = (text, element, text_first) => {
                const label = document.createElement('label');
                const span = document.createElement('span');
                span.innerText = text;
                label.append(...(text_first ? [span, element] : [element, span]));
                return label;
            };
            const make_checkbox = (name, checked) => {
                const checkbox = document.createElement('input');
                checkbox.type = 'checkbox';
                checkbox.dataset.setting = name;
                checkbox.checked = checked;
                return checkbox;
            };
            
            for(const log of this.print_logs){
                const settings = log.settings || {'interval':'none', 'delete':true, 'sections':0, 'orientation':'auto', 'share':true};
                const log_el = document.createElement('div');
                log_el.className = 'extension-privacy-manager-print-log';
                
                const row_el = document.createElement('div');
                row_el.className = 'extension-privacy-manager-print-row';
                const title_el = document.createElement('span');
                title_el.className = 'extension-privacy-manager-print-log-title';
                title_el.innerText = log.title;
                const interval_el = make_dropdown('interval', 'How often to print ' + log.title, Object.entries(intervals), settings.interval);
                row_el.append(title_el, interval_el);
                log_el.append(row_el);
                
                if(log.data_type == 'metricsOther'){ // text can't be shown as a graph
                    interval_el.disabled = true;
                    interval_el.value = 'none';
                    interval_el.title = 'This log contains text, which can not be printed as a graph';
                }
                
                const options_el = document.createElement('div');
                options_el.className = 'extension-privacy-manager-print-options';
                const sections = [['0', 'Automatic']];
                for(let i = 1; i <= 8; i++){
                    sections.push([String(i), String(i)]);
                }
                const share_label = make_label('May share a page with other logs to save paper', make_checkbox('share', settings.share));
                share_label.dataset.role = 'share';
                const icon_el = document.createElement('span');
                icon_el.dataset.role = 'icon';
                options_el.append(
                    icon_el,
                    make_label('Graphs per print', make_dropdown('sections', 'Graphs per print', sections, String(settings.sections)), true),
                    make_label('Orientation', make_dropdown('orientation', 'Orientation', [['auto', 'Automatic'], ['landscape', 'Landscape'], ['portrait', 'Portrait']], settings.orientation), true),
                    make_label('Erase the digital data that was printed', make_checkbox('delete', settings.delete)),
                    share_label
                );
                const note_el = document.createElement('p');
                note_el.dataset.role = 'note';
                const warning_el = document.createElement('p');
                warning_el.className = 'extension-privacy-manager-print-warning';
                log_el.append(options_el, note_el, warning_el);
                
                log_el.addEventListener('change', () => {
                    this.print_setting_changed(row_el, title_el);
                });
                log.element = log_el;
                list_el.append(log_el);
            }
            this.update_print_options();
        }


        // The settings as they are currently shown on the page
        get_print_settings(){
            const logs = {};
            for(const log of this.print_logs || []){
                const get = (name) => log.element.querySelector('[data-setting="' + name + '"]');
                if(get('interval').value != 'none'){
                    logs[log.id] = {
                        'interval': get('interval').value,
                        'delete': get('delete').checked,
                        'sections': Number(get('sections').value),
                        'orientation': get('orientation').value,
                        'share': get('share').checked,
                        'title': log.title,
                        'unit': log.unit
                    };
                }
            }
            const quiet = {
                'enabled': document.getElementById('extension-privacy-manager-print-quiet-enabled').checked,
                'start': Number(document.getElementById('extension-privacy-manager-print-quiet-start').value),
                'end': Number(document.getElementById('extension-privacy-manager-print-quiet-end').value)
            };
            return {'printer': document.getElementById('extension-privacy-manager-print-printer').value, 'logs': logs, 'quiet': quiet};
        }


        // Shows only the options that matter, and explains their effect
        update_print_options(){
            if(!this.print_info){
                return; // still loading
            }
            const current = this.get_print_settings();
            const on_pages = current.printer != 'peripage';
            document.getElementById('extension-privacy-manager-print-bluetooth').style.display = on_pages ? 'none' : '';
            const groups = {};
            
            for(const log of this.print_logs || []){
                const settings = current.logs[log.id];
                const role = (name) => log.element.querySelector('[data-role="' + name + '"]');
                const warning_el = log.element.querySelector('.extension-privacy-manager-print-warning');
                log.element.querySelector('.extension-privacy-manager-print-options').style.display = settings ? '' : 'none';
                role('note').innerText = '';
                warning_el.innerText = '';
                if(settings){
                    const sections = settings.sections || this.print_info.auto_sections[settings.interval];
                    const orientation = settings.orientation == 'auto' ? (sections > 4 ? 'portrait' : 'landscape') : settings.orientation;
                    role('icon').innerHTML = this.get_print_icon(sections, orientation);
                    role('share').style.display = on_pages ? '' : 'none';
                    
                    const saved = this.print_info.print.print_logs[log.id];
                    if(saved && saved.interval == settings.interval && this.print_info.print.printer){
                        role('note').innerText = 'Next print: ' + new Date(saved.next_print * 1000).toLocaleString([], {'weekday':'short', 'day':'numeric', 'month':'short', 'hour':'2-digit', 'minute':'2-digit'})
                            + (saved.last_print ? '. Last print: ' + new Date(saved.last_print * 1000).toLocaleString([], {'weekday':'short', 'day':'numeric', 'month':'short', 'hour':'2-digit', 'minute':'2-digit'}) : '');
                    }
                    if(saved && saved.error){
                        warning_el.innerText = 'The last print failed, so its data was kept. ' + saved.error;
                    }
                    else if(log.max_age > 0 && log.max_age < this.print_info.intervals[settings.interval] * 60000){
                        warning_el.innerText = 'The controller only keeps the last ' + Math.round(log.max_age / 8640000) / 10 + ' days of this log, so part of the data will be gone before it is printed. Print it more often to avoid that.';
                    }
                    
                    const key = settings.share ? settings.interval + orientation : log.id;
                    groups[key] = groups[key] || {'interval':settings.interval, 'limit':this.print_info.rows_per_page[orientation], 'counts':[]};
                    groups[key].counts.push(sections);
                }
                warning_el.style.display = warning_el.innerText ? '' : 'none';
            }
            
            // How much paper will this use? This divides the graphs over pages in the same way as the backend.
            let pages_per_day = 0;
            for(const group of Object.values(groups)){
                let pages = 1;
                let used = 0;
                for(const count of group.counts){
                    if(used + count > group.limit && used > 0){
                        pages++;
                        used = 0;
                    }
                    used += count;
                }
                pages_per_day += pages * 1440 / this.print_info.intervals[group.interval];
            }
            const paper_el = document.getElementById('extension-privacy-manager-print-paper');
            paper_el.innerText = '';
            paper_el.className = '';
            if(on_pages && pages_per_day > 0){
                const round = (number) => number < 10 ? Math.round(number * 10) / 10 : Math.round(number);
                paper_el.innerText = 'This uses up to about ' + (pages_per_day >= 1 ? round(pages_per_day) + ' sheets of paper per day.' : round(pages_per_day * 30) + ' sheets of paper per month.');
                if(pages_per_day > 12){
                    paper_el.innerText += ' To save paper, print less often with more graphs per print. For example, every 2 hours with 8 graphs shows the same detail as every 15 minutes, on an eighth of the paper.';
                    paper_el.className = 'extension-privacy-manager-print-warning';
                }
            }
            
            const printer = this.print_info.printers.find((item) => 'cups:' + item.name == current.printer);
            let note = '';
            if(current.printer == ''){
                note = 'Nothing will be printed or deleted until you select a printer.';
            }
            else if(!on_pages && !this.print_info['persistent']['printer_mac']){
                note = 'This printer will be used once you have set it up below.';
            }
            else if(!printer || !printer.confirms){
                note = 'This printer can not confirm that the paper really came out. If it runs out of paper, data may be deleted without being printed.';
            }
            else{
                note = 'Data is only deleted after this printer confirms that the print is done.';
            }
            if(current.printer != ''){
                note += ' Scheduled prints stay in the printer until someone picks them up, so place it somewhere private.';
            }
            document.getElementById('extension-privacy-manager-print-printer-note').innerText = note;
        }


        // A tiny drawing of the page
        get_print_icon(sections, orientation){
            const width = orientation == 'landscape' ? 44 : 32;
            const height = orientation == 'landscape' ? 32 : 44;
            const x = (48 - width) / 2;
            const y = (48 - height) / 2;
            const row = (height - 6) / sections;
            let svg = `<svg viewBox="0 0 48 48" aria-hidden="true"><rect x="${x}" y="${y}" width="${width}" height="${height}" rx="2" fill="white"/>`;
            for(let i = 0; i < sections; i++){
                const middle = y + 3 + row * (i + 0.5);
                const swing = Math.min(5, row * 0.35);
                const step = (width - 8) / 4;
                svg += `<path d="M${x + 4} ${middle + swing} l${step} ${-2 * swing} l${step} ${1.5 * swing} l${step} ${-swing} l${step} ${swing}" fill="none" stroke="#333" stroke-width="1.2"/>`;
            }
            return svg + '</svg>';
        }


        // Every change is saved right away. The result is shown next to what was changed: in row_el, after the element after_el or else at the end.
        print_setting_changed(row_el, after_el=null){
            this.print_settings_changed = true;
            this.update_print_options();
            if(!this.print_saved_el || !this.print_saved_el.isConnected){
                this.print_saved_el = document.createElement('span');
                this.print_saved_el.setAttribute('role', 'status');
            }
            this.show_print_saved('');
            if(after_el){
                after_el.after(this.print_saved_el);
            }
            else{
                row_el.append(this.print_saved_el);
            }
            this.save_print_settings();
        }


        show_print_saved(text, failed=false){
            const saved_el = this.print_saved_el;
            clearTimeout(this.print_saved_timeout);
            if(!saved_el){
                return;
            }
            saved_el.className = failed ? 'extension-privacy-manager-print-not-saved' : 'extension-privacy-manager-print-saved';
            saved_el.innerText = text;
            if(failed){
                const button = document.createElement('button');
                button.type = 'button';
                button.className = 'text-button';
                button.innerText = 'Try again';
                button.addEventListener('click', () => this.save_print_settings());
                saved_el.append(button);
            }
            else if(text != ''){
                this.print_saved_timeout = setTimeout(() => {
                    saved_el.innerText = '';
                }, 3000);
            }
        }


        // Saves one at a time and in the right order. If something was changed while saving, then that is saved right after it.
        save_print_settings(){
            if(!this.print_info){
                return; // still loading. Saving now would erase the settings.
            }
            const settings = this.get_print_settings();
            if(settings.printer == 'peripage' && !this.print_info['persistent']['printer_mac']){
                this.print_next_save = null;
                this.show_print_saved('Not saved yet. First do a Bluetooth scan to find the PeriPage printer.', true);
                return;
            }
            this.print_next_save = settings;
            if(!this.print_saving){
                this.print_saving = this.save_print_settings_now().finally(() => {
                    this.print_saving = null;
                });
            }
        }


        async save_print_settings_now(){
            while(this.print_next_save){
                const settings = this.print_next_save;
                this.print_next_save = null;
                try{
                    const body = await window.API.postJson(`/extensions/${this.id}/api/print_settings`, settings);
                    if(body.state != 'ok'){
                        throw new Error(body.message);
                    }
                    if(this.print_next_save || !this.print_info || !document.getElementById('extension-privacy-manager-print-logs')){
                        continue; // there is a newer change, or another page was opened
                    }
                    this.print_settings_changed = false;
                    this.print_info.print = body.print;
                    this.update_print_options();
                    this.show_print_status(body.print);
                    this.show_print_saved('\u2713 Saved');
                }
                catch(e){
                    console.log("Privacy manager: error while saving print settings: ", e);
                    if(!this.print_next_save){
                        this.show_print_saved('Not saved. ' + (e && e.message ? e.message : 'Could not connect to the controller.'), true);
                    }
                }
            }
        }


        // Shows the pages, each with a download button above it. The button is hidden in kiosk mode (see the CSS).
        add_preview_images(preview_el, images, name){
            images.forEach((data, index) => {
                const source = 'data:image/png;base64,' + data;
                const page = images.length > 1 ? ' page ' + (index + 1) : '';
                const link = document.createElement('a');
                link.className = 'text-button extension-privacy-manager-preview-download';
                link.href = source;
                link.download = (name + page).replace(/[\\/:*?"<>|]+/g, '-') + '.png';
                link.title = 'Download' + page;
                link.setAttribute('aria-label', 'Download' + page);
                link.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 20h16" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
                const image = document.createElement('img');
                image.src = source;
                image.alt = 'Preview of a printed page';
                const page_el = document.createElement('div');
                page_el.className = 'extension-privacy-manager-preview-page';
                page_el.append(image, link);
                preview_el.append(page_el);
            });
        }


        // For example 2026-12-22, in local time
        get_file_date(timestamp){
            const date = new Date(timestamp);
            return [date.getFullYear(), date.getMonth() + 1, date.getDate()].map((part) => String(part).padStart(2, '0')).join('-');
        }


        show_print_preview(){
            const preview_el = document.getElementById('extension-privacy-manager-print-preview');
            if(!this.print_info){
                return; // still loading
            }
            const settings = this.get_print_settings();
            if(Object.keys(settings.logs).length == 0){
                preview_el.innerText = 'First select how frequently a log should be printed.';
                return;
            }
            preview_el.innerText = 'Creating the preview...';
            window.API.postJson(`/extensions/${this.id}/api/print_preview`, settings).then((body) => {
                if(body.state != 'ok'){
                    throw new Error(body.message);
                }
                preview_el.innerText = '';
                const text_el = document.createElement('p');
                text_el.innerText = 'This is what the most recent scheduled print would have looked like. Nothing was printed or deleted.';
                if(body.total > body.images.length){
                    text_el.innerText += ' Only the first ' + body.images.length + ' of ' + body.total + ' are shown.';
                }
                if(body.empty.length){
                    text_el.innerText += ' No data in that period: ' + body.empty.join(', ') + '.';
                }
                preview_el.append(text_el);
                this.add_preview_images(preview_el, body.images, 'Print preview ' + this.get_file_date(Date.now()));
            }).catch((e) => {
                preview_el.innerText = 'Could not create the preview. ' + (e && e.message ? e.message : '');
            });
        }


        async print_now(){
            if(!await this.print_settings_are_saved()){
                return;
            }
            const saved = Object.values(this.print_info ? this.print_info.print.print_logs : {});
            const deleted = saved.filter((settings) => settings.delete).map((settings) => settings.title);
            const sure = await this.confirm({
                'text': 'This prints everything the selected logs have collected since their previous print. ' + (deleted.length ? 'Afterwards, the printed data of these logs is erased from the controller:' : 'No data is erased.'),
                'list': deleted,
                'yes': deleted.length ? 'Print and erase' : 'Print',
                'permanent': deleted.length > 0
            });
            if(sure){
                this.start_print('print_now');
            }
        }


        // Printing uses the settings on the controller, so those must be the same as what is on the page
        async print_settings_are_saved(){
            await this.print_saving;
            if(this.print_settings_changed){
                this.show_message('Your last change could not be saved, so nothing was printed. The reason is shown next to that change.');
            }
            return !this.print_settings_changed;
        }


        async start_print(command){
            if(!await this.print_settings_are_saved()){
                return;
            }
            this.print_testing = command == 'print_test_page';
            window.API.postJson(`/extensions/${this.id}/api/${command}`).then((body) => {
                if(body.state != 'ok'){
                    this.show_message(body.message);
                }
                else{
                    this.show_print_status(body.print);
                }
            }).catch((e) => {
                console.log("Privacy manager: error while starting print: ", e);
                this.show_message('Could not connect to the controller.');
            });
        }


        // PRINT A PERIOD OF A SINGLE LOG
        
        open_print_period(){
            const get = (name) => document.getElementById('extension-privacy-manager-print-period-' + name);
            const log = (this.sculptor_logs || []).find((item) => this.sculptor_log && String(item.id) == this.sculptor_log.id);
            if(!log){
                return;
            }
            this.period_log = {'id': this.sculptor_log.id, 'data_type': this.sculptor_log.data_type, 'title': log.nice_name, 'unit': ''};
            this.period_printing = false;
            
            // Start with the period that is visible, in whole minutes
            const to_text = (time) => {
                const date = new Date(time);
                return new Date(time - date.getTimezoneOffset() * 60000).toISOString().substring(0, 16);
            };
            const start = Math.max(this.sculptor_view[0], this.min_time.getTime());
            const end = Math.min(this.sculptor_view[1], this.max_time.getTime());
            get('start').value = to_text(start);
            get('end').value = to_text(end + 60000);
            
            get('log').innerText = log.nice_name;
            get('sheets').value = '1';
            get('orientation').value = 'landscape';
            get('graphs').innerHTML = '';
            get('delete').checked = false; // must always be a deliberate choice
            get('status').innerText = '';
            document.getElementById('extension-privacy-manager-print-period').style.display = 'flex';
            get('window').focus();
            
            // Which printer is used, and in which unit was this measured?
            this.period_printer = null;
            const period_log = this.period_log;
            const description = JSON.parse(log.name);
            Promise.all([
                window.API.postJson(`/extensions/${this.id}/api/print_state`),
                window.API.getThings().catch(() => [])
            ]).then(([body, things]) => {
                if(period_log != this.period_log){return}
                if(body.state != 'ok'){
                    throw new Error(body.message);
                }
                const thing = Object.values(things).find((item) => item.href.substr(item.href.lastIndexOf('/') + 1) == description.thing);
                const property = thing && thing.properties ? thing.properties[description.property] : null;
                period_log.unit = this.get_short_unit(property ? property.unit : '');
                this.period_printer = body.print.printer;
                this.update_print_period();
            }).catch((e) => {
                if(period_log != this.period_log){return}
                console.log("Privacy manager: error while opening print period: ", e);
                get('note').innerText = 'Could not connect to the controller. Please close this and try again.';
            });
            get('note').innerText = 'Creating the preview...';
            get('preview').innerHTML = '';
            get('print').disabled = true;
        }


        close_print_period(){
            document.getElementById('extension-privacy-manager-print-period').style.display = 'none';
            document.getElementById('extension-privacy-manager-print-period-preview').innerHTML = '';
            clearTimeout(this.period_timeout);
            this.period_log = null;
            document.getElementById('extension-privacy-manager-print-period-open').focus();
        }


        // Shows a new preview. Printing is only possible once the preview shows what will be printed.
        update_print_period(){
            const get = (name) => document.getElementById('extension-privacy-manager-print-period-' + name);
            if(!this.period_log || this.period_printer === null){
                return; // closed, or still loading
            }
            const log = this.period_log;
            const on_roll = this.period_printer == 'peripage';
            get('sheets-label').style.display = on_roll ? 'none' : '';
            get('graphs-label').innerText = on_roll ? 'Graphs' : 'Graphs per sheet';
            
            // Portrait has room for more graphs
            const most = get('orientation').value == 'portrait' ? 12 : 8;
            const graphs = Math.min(most, parseInt(get('graphs').value || 4));
            get('graphs').innerHTML = '';
            for(let i = 1; i <= most; i++){
                get('graphs').add(new Option(i, i));
            }
            get('graphs').value = String(graphs);
            
            get('print').disabled = true;
            this.period_settings = null;
            const start = new Date(get('start').value).getTime();
            const end = new Date(get('end').value).getTime();
            clearTimeout(this.period_timeout);
            if(isNaN(start) || isNaN(end)){
                get('note').innerText = 'Please select a valid start and end.';
                get('preview').innerHTML = '';
                return;
            }
            const settings = {
                'log_id': log.id,
                'title': log.title,
                'unit': log.unit,
                'start': start,
                'end': end,
                'sheets': on_roll ? 1 : parseInt(get('sheets').value),
                'graphs': graphs,
                'orientation': get('orientation').value,
                'delete': get('delete').checked
            };
            this.period_request = (this.period_request || 0) + 1; // if something is changed in the meantime, then the response is ignored
            const request = this.period_request;
            get('note').innerText = 'Creating the preview...';
            get('preview').classList.add('extension-privacy-manager-outdated'); // the note is below the preview, so it may be out of view
            this.period_timeout = setTimeout(() => {
                window.API.postJson(`/extensions/${this.id}/api/print_period_preview`, settings).then((body) => {
                    if(request != this.period_request || log != this.period_log){return}
                    if(body.state != 'ok'){
                        throw new Error(body.message);
                    }
                    let note = body.points.toLocaleString() + (body.points == 1 ? ' measurement' : ' measurements');
                    if(!on_roll){
                        note += ' on ' + body.total + (body.total == 1 ? ' sheet' : ' sheets') + ' of paper.';
                    }
                    else{
                        note += '.';
                    }
                    if(body.total > body.images.length){
                        note += ' Only the first ' + body.images.length + ' sheets are shown here.';
                    }
                    if(this.period_printer == ''){
                        note += ' To print this, first select a printer under Print.';
                    }
                    else{
                        note += ' Printer: ' + (on_roll ? 'PeriPage' : this.period_printer.replace('cups:', '').replaceAll('_', ' ')) + '.';
                    }
                    get('note').innerText = note;
                    get('preview').innerHTML = '';
                    get('preview').classList.remove('extension-privacy-manager-outdated');
                    this.add_preview_images(get('preview'), body.images, log.title + ' ' + this.get_file_date(start) + ' to ' + this.get_file_date(end));
                    this.period_settings = settings;
                    get('print').disabled = this.period_printer == '' || this.period_printing;
                }).catch((e) => {
                    if(request != this.period_request || log != this.period_log){return}
                    get('note').innerText = 'Could not create the preview. ' + (e && e.message ? e.message : '');
                    get('preview').innerHTML = '';
                });
            }, 500);
        }


        async print_period(){
            const settings = this.period_settings;
            if(!settings || this.period_printing){
                return;
            }
            if(settings.delete){
                const options = {'day':'numeric', 'month':'short', 'year':'numeric', 'hour':'2-digit', 'minute':'2-digit'};
                const sure = await this.confirm({
                    'text': 'After printing, all data of ' + settings.title + ' between ' + new Date(settings.start).toLocaleString([], options) + ' and ' + new Date(settings.end).toLocaleString([], options) + ' is erased from the controller.',
                    'yes': 'Print and erase',
                    'permanent': true
                });
                if(!sure){
                    return;
                }
            }
            const status_el = document.getElementById('extension-privacy-manager-print-period-status');
            const print_button = document.getElementById('extension-privacy-manager-print-period-print');
            print_button.disabled = true;
            window.API.postJson(`/extensions/${this.id}/api/print_period`, settings).then((body) => {
                if(body.state != 'ok'){
                    status_el.innerText = body.message;
                    print_button.disabled = this.period_settings == null;
                    return;
                }
                this.period_printing = true;
                this.show_print_status(body.print);
            }).catch((e) => {
                console.log("Privacy manager: error while printing a period: ", e);
                status_el.innerText = 'Could not connect to the controller.';
                print_button.disabled = this.period_settings == null;
            });
        }


        // Shows how the print of a period is going, and what is left of the log once that data was erased
        show_print_period_status(state){
            if(!this.period_printing){
                return;
            }
            document.getElementById('extension-privacy-manager-print-period-status').innerText = state.busy ? 'Printing...' : state.message;
            if(!state.busy){
                this.period_printing = false;
                document.getElementById('extension-privacy-manager-print-period-print').disabled = this.period_settings == null || this.period_printer == '';
                if(state.message.includes('erased') && this.sculptor_log){
                    document.getElementById('extension-privacy-manager-thing-options').style.display = 'none';
                    document.getElementById('extension-privacy-manager-print-period-print').disabled = true; // there is nothing left to print
                    this.period_settings = null;
                    this.load_thing_data(this.sculptor_log.id, this.sculptor_log.data_type, this.sculptor_view);
                }
            }
        }


        // Shows when the next scheduled print will start. This counts down for as long as the page is open.
        show_next_print(state){
            clearTimeout(this.next_print_timeout);
            const next_el = document.getElementById('extension-privacy-manager-print-next');
            if(!next_el){
                return; // another page was opened
            }
            const next = state.next;
            next_el.style.display = next && !state.busy ? '' : 'none';
            if(!next || state.busy){
                return;
            }
            const minutes = Math.ceil((next.time * 1000 - Date.now()) / 60000);
            const date = new Date(next.time * 1000);
            const time = date.toLocaleTimeString([], {'hour':'2-digit', 'minute':'2-digit'});
            const plural = (amount, word) => amount + ' ' + word + (amount == 1 ? '' : 's');
            let text = 'The next print will start ';
            if(minutes < 1){
                text += 'any moment now';
            }
            else if(minutes < 60){
                text += 'in ' + plural(minutes, 'minute') + ', at ' + time;
            }
            else if(minutes < 1440){
                text += 'in ' + plural(Math.floor(minutes / 60), 'hour') + (minutes % 60 ? ' and ' + plural(minutes % 60, 'minute') : '') + ', at ' + time;
            }
            else{
                text += 'on ' + date.toLocaleDateString([], {'weekday':'long', 'day':'numeric', 'month':'long'}) + ' at ' + time;
            }
            text += ': ' + plural(next.logs, 'log') + ', about ' + (state.printer == 'peripage' ? plural(next.graphs, 'graph') + ' on a roll of paper' : plural(next.pages, 'page')) + '.';
            next_el.innerText = text;
            
            this.next_print_timeout = setTimeout(() => {
                if(minutes >= 1){
                    this.show_next_print(state);
                    return;
                }
                window.API.postJson(`/extensions/${this.id}/api/print_state`).then((body) => {
                    this.show_print_status(body.print);
                }).catch((e) => {
                    console.log("Privacy manager: could not get print state: ", e);
                });
            }, 15000);
        }


        // Follows the progress for as long as something is being printed
        show_print_status(state){
            const status_el = document.getElementById('extension-privacy-manager-print-status');
            if(!status_el){
                return; // another page was opened
            }
            // How the test page is going is shown next to its button
            const test_status_el = document.getElementById('extension-privacy-manager-print-test-status');
            status_el.innerText = '';
            test_status_el.innerText = '';
            (this.print_testing ? test_status_el : status_el).innerText = state.busy ? 'Printing...' : state.message;
            this.show_print_period_status(state);
            this.show_next_print(state);
            const was_busy = this.print_busy;
            this.print_busy = state.busy;
            clearTimeout(this.print_status_timeout);
            if(state.busy){
                this.print_status_timeout = setTimeout(() => {
                    window.API.postJson(`/extensions/${this.id}/api/print_state`).then((body) => {
                        this.show_print_status(body.print);
                    }).catch((e) => {
                        console.log("Privacy manager: could not get print state: ", e);
                    });
                }, 3000);
            }
            else if(was_busy && this.print_info){
                this.print_info.print = state;
                this.update_print_options();
            }
        }



        // NAMES OF LOGS
        
        // Remembers the titles of all things and their properties
        update_thing_titles(things){
            this.thing_title_lookup_table = {}; // forget about things that have since been removed
            for(const thing of Object.values(things)){
                const properties = {};
                for(const property_id in thing.properties){
                    properties[property_id] = thing.properties[property_id].title;
                }
                this.thing_title_lookup_table[thing.href.substr(thing.href.lastIndexOf('/') + 1)] = {'title': thing.title, 'properties': properties};
            }
        }


        // Turns the technical name of a property into something readable. This is only used if Candle doesn't know its title (anymore).
        // For example: z2m-0xa4c138b4793c8e79-soil_moisture, or property-Endpoint1-TemperatureMeasurement-MeasuredValue
        get_readable_property(property_id, thing_id){
            let name = String(property_id);
            if(name.startsWith(thing_id + '-')){
                name = name.substring(thing_id.length + 1);
            }
            if(String(thing_id).startsWith('matter-')){
                name = name.replace(/^property-Endpoint\d+-/, ''); // any endpoint number
                name = name.replace(/-MeasuredValue$/, '').replace(/Measurement(?=-|$)/, '');
                name = name.split('-').filter((part, index, parts) => part != parts[index - 1]).join('-'); // OnOff-OnOff
            }
            name = name.replace(/([a-z0-9])(?=[A-Z])/g, '$1 ').replace(/ [A-Z](?=[a-z])/g, (match) => match.toLowerCase()); // un-camelcase
            name = name.replace(/[_-]+/g, ' ').trim();
            if(String(thing_id).startsWith('matter-')){
                name = name.replace(/ ([A-Z])(?=[a-z])/g, (match) => match.toLowerCase());
            }
            return name == '' ? String(property_id) : name.charAt(0).toUpperCase() + name.substring(1);
        }


        // Ids can be very long
        get_short_id(thing_id){
            thing_id = String(thing_id);
            return thing_id.length > 24 || /0x[0-9a-f]{12,}/.test(thing_id) ? thing_id.split('-')[0] + '\u2026' + thing_id.slice(-4) : thing_id;
        }


        get_log_name(thing_id, property_id, things_loaded=true){
            const thing = this.thing_title_lookup_table[thing_id];
            const property_title = thing ? thing.properties[property_id] : null;
            const property = property_title ? property_title.replace(/_/g, ' ') : this.get_readable_property(property_id, thing_id);
            if(thing){
                return thing.title + ' - ' + property;
            }
            // The device is not available, but its data still exists, so it should still be shown
            return things_loaded ? property + ' (removed device ' + this.get_short_id(thing_id) + ')' : this.get_short_id(thing_id) + ' - ' + property;
        }


        // Gives every log a readable title. If some would get the same title, then a detail is added to tell them apart.
        update_log_titles(logs, things_loaded=true){
            const groups = {};
            for(const log of logs){
                if(typeof log.property != 'undefined'){
                    const title = this.get_log_name(log.thing, log.property, things_loaded);
                    (groups[title] = groups[title] || []).push(log);
                }
            }
            this.log_titles = {};
            for(const title in groups){
                const group = groups[title];
                const details = [
                    () => '',
                    (log) => ' (' + this.get_short_id(log.thing) + ')',
                    (log) => ' (part ' + (String(log.property).match(/Endpoint(\d+)/) || ['', '?'])[1] + ')',
                    (log) => ' (log ' + log.id + ')'
                ];
                const detail = details.find((option) => new Set(group.map(option)).size == group.length);
                for(const log of group){
                    this.log_titles[log.id] = title + detail(log);
                }
            }
        }


        // Turns the description of a log into a readable title
        get_log_title(log_id, description, things_loaded=true){
            if(this.log_titles && this.log_titles[log_id]){
                return this.log_titles[log_id];
            }
            const dataline = JSON.parse(description); // a new log
            return this.get_log_name(dataline['thing'], dataline['property'] || dataline['action'] || dataline['event'] || '', things_loaded);
        }


        // HELPER METHODS

        hasClass(ele, cls) {
            //console.log(ele);
            //console.log(cls);
            return !!ele.className.match(new RegExp('(\\s|^)' + cls + '(\\s|$)'));
        }

        addClass(ele, cls) {
            if (!this.hasClass(ele, cls)) ele.className += " " + cls;
        }

        removeClass(ele, cls) {
            if (this.hasClass(ele, cls)) {
                var reg = new RegExp('(\\s|^)' + cls + '(\\s|$)');
                ele.className = ele.className.replace(reg, ' ');
            }
        }


    }
    new PrivacyManager();

})();