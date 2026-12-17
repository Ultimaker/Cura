"""
                                                    "Base Layers First"
                                            a post processor for UltiMaker Cura
                                        by GregValiant (Greg Foresi) November 2026
                                               (original concept by 'EdoFro')
                                     released under the terms of the LGPLv3 or higher
------------------------------------------------------------------------------------------------------------------------------
    This script is strictly for use in 'One-at-a-Time' Print Sequence.
    ~ This script will take the ';LAYER:0's' (and any raft layers) of each model and group them into a new single layer that will replace the original Layer:0.  That layer will print 'All at Once'.  Starting with the 2nd layer, all models will finish in 'One-at-a-Time' print sequence.
    ~ Supports: Firmware Retraction, both Absolute and Relative Extrusion, Adaptive Layers, and Rafts.

    Rules:
    * Because this is a post-processor; You must slice and save the Gcode and then open the Gcode file in Cura for the valid preview of how the file will actually print.
    * 'Print Sequence' == 'One at a Time' is required.
    * If you have 'DisplayInfoOnLCD' enabled then you are advised to run this script prior to it so that DisplayInfo will catch the elapsed times and the layer numbers correctly.
    * When applicable ~ 'Base Layers First' must run before 'Pause at Height'.
    * 'Base Layers First' is incompatible if both 'Rafts' and 'Pause at Height' are enabled.  One or the other is fine.
    * Debugging was extensive. Cura has a lot of options. You need to inspect the preview closely to make sure the print will be as you expect.
"""

from UM.Application import Application
from ..Script import Script
import re
from UM.Message import Message
from UM.Logger import Logger

class BaseLayersFirst(Script):

    def getSettingDataString(self):
        return """{
            "name": "Base Layers First (OneAtATime)",
            "key": "BaseLayersFirst",
            "metadata": {},
            "version": 2,
            "settings": {
                "base_layers_first_enabled":
                {
                    "label": "Enable 'Base Layers First'",
                    "description": "Enables the script so it will run.  This script will move all the individual 'Initial Layers' (and any raft layers) into a single layer that will print first.  That allows you to see if all the prints start properly. Please note: #1. 'One-at-a-Time' is required.  #2. You cannot use 'Raft' AND 'PauseAtHeight'.  Either one or the other will work.  Double-check the G-Code when using PauseAtHeight or FilamentChange to insure that your pauses are where you thought they would be.",
                    "type": "bool",
                    "default_value": true,
                    "enabled": true
                },
                "script_option":
                {
                    "label": "Script Options",
                    "description": "'Base Layers 1st' will shuffle the 'Initial Layers' of a One-at-a-Time file so that all the Layer:0s (and any raft layers) print first.  'Renumber Only' will simply renumber the layers so the file will preview as a 'One-at-a-Time' file when opened in any Gcode viewer.",
                    "type": "enum",
                    "options": {
                        "base_layers_first": "Base Layers 1st",
                        "renumber_only": "Renumber Only" },
                    "default_value": "base_layers_first",
                    "enabled": "base_layers_first_enabled"
                }
            }
        }"""

    def execute(self, data):
        # Exit if the script is not enabled
        script_is_enabled = bool(self.getSettingValueByKey("base_layers_first_enabled"))
        if not script_is_enabled:
            data[0] += ";  [Base Layers First] Not enabled\n"
            Logger.info(f"\n[Base Layers First] Not enabled")
            return data

        # Exit if the data has already been post-processed, or if it is a Gcode file.
        for layer in data:
            if ";POSTPROCESSED" in layer:
                Logger.info(f"\n[Base Layers First] already post processed.")
                return data
            if ";LAYER:" in layer:
                break

        # Define the global_stack and pull the settings from the active extruder.
        self.global_stack = Application.getInstance().getGlobalContainerStack()
        # Multi-extruder printers may only have a single extruder enabled to use 'One-at-a-Time' print sequence.
        self.extruder = [extruder for extruder in self.global_stack.extruderList if extruder.isEnabled]
        # Get the extruder count
        extruder_count = self.global_stack.getProperty("machine_extruder_count", "value")
        # Find the enabled extruder so the script will use its settings
        for num in range(0, extruder_count):
            if self.extruder[num].isEnabled:
                self.active_extruder = num
                break

        # Find out if the bed adhesion is 'raft'
        if self.global_stack.getProperty("adhesion_type", "value") == "raft":
            self.raft_enabled = True
        else:
            self.raft_enabled = False

        # Get the Print Sequence from Cura
        if self.global_stack.getProperty("print_sequence", "value") == "one_at_a_time":
            one_at_a_time = True
        else:
            one_at_a_time = False

        # If "one at a time" is not enabled then leave a message and exit the script.
        if not one_at_a_time:
            Message(title = "​🚫 [Base Layers First] Did NOT run ​🚫", text = "Print Sequence must be set to 'One at a Time'.").show()
            Logger.info("\n[Base Layers First] Did NOT run. Print Sequence must be set to 'One at a Time'.")
            data[0] += ";  [Base Layers First] Did not run.  Print Sequence must be 'One At A Time'.\n"
            return data

        # If the script_option is renumber only...
        script_option = self.getSettingValueByKey("script_option")
        if script_option == "renumber_only" and one_at_a_time:
            self._RenumberOnly(data)
            return data

        # Define additional variables.
        self.speed_z_hop = int(self.extruder[self.active_extruder].getProperty("speed_z_hop", "value") * 60)
        self.max_accel_z = self.extruder[self.active_extruder].getProperty("machine_max_acceleration_z", "value")
        self.layer_height = str(self.global_stack.getProperty("layer_height", "value"))
        self.layer_height_0 = str(self.global_stack.getProperty("layer_height_0", "value"))
        self.speed_travel = int(self.extruder[self.active_extruder].getProperty("speed_travel", "value")) * 60
        self.accel_print = int(self.extruder[self.active_extruder].getProperty("acceleration_print", "value"))
        self.matl_print_temp_0 = self.extruder[self.active_extruder].getProperty("material_print_temperature_layer_0", "value")
        self.matl_print_temp = self.extruder[self.active_extruder].getProperty("material_print_temperature", "value")
        self.matl_bed_temp_0 = self.global_stack.getProperty("material_bed_temperature_layer_0", "value")
        self.matl_bed_temp = self.global_stack.getProperty("material_bed_temperature", "value")
        self.has_heated_bed = self.global_stack.getProperty("machine_heated_bed", "value")
        self.layer_0_total_time = 0.0
        self.new_travel_list = []
        self.e_list = []
        self.filament_is_retracted = False
        self.retraction_retract_speed = self.extruder[self.active_extruder].getProperty("retraction_retract_speed", "value") * 60
        self.retraction_prime_speed = self.extruder[self.active_extruder].getProperty("retraction_prime_speed", "value") * 60
        self.retraction_amount = self.extruder[self.active_extruder].getProperty("retraction_amount", "value")
        self.firmware_retraction = bool(self.global_stack.getProperty("machine_firmware_retract", "value"))

        if "UltiGCode" in self.global_stack.getProperty("machine_gcode_flavor", "value"):
            self.UltiGCode = True
        else:
            self.UltiGCode = False
        self.machine_nozzle_temp_enabled = self.global_stack.getProperty("machine_nozzle_temp_enabled", "value")
        self.absolute_extrusion = not bool(self.global_stack.getProperty("relative_extrusion", "value"))
        self.final_extrusion_type = "M82 ; BLF Absolute extrusion" if self.absolute_extrusion else "M83 ; BLF Relative extrusion"

        if self.raft_enabled:
            self.init_layer_height = self.extruder[self.active_extruder].getProperty("raft_base_thickness", "value")
        else:
            self.init_layer_height = self.layer_height_0

        # A check to insure the user knows that 'Raft' combined with 'PauseAtHeight' doesn't work.  The script will exit.
        criteria = "pause_at_height"
        if self._PostProcessorOrderWarning(criteria):
            if self.raft_enabled:
                Logger.info("\n[Base Layers First] Did NOT run. Both 'Raft' AND 'PauseAtHeight' are enabled.")
                Message(title = "🚫[Base Layers First]🚫", text = "Cannot be used when both 'Raft' and 'PauseAtHeight' are enabled. The script did not run.").show()
                return data
            elif not self.raft_enabled:
                Logger.info("\n[Base Layers First] Did NOT run.  It must be above 'Pause at Height' in the Post Processor list so it runs before 'Pause at Height'.")
                Message(title = "🚫[Base Layers First]🚫", text = "Did NOT run.  It must be above 'Pause at Height' in the Post Processor list so it runs before 'Pause at Height')").show()
                return data

        # A warning to insure that the user knows 'Base Layers First' should run before 'DisplayInfoOnLCD'
        criteria = "display_info"
        if self._PostProcessorOrderWarning(criteria):
            Message(title = "⚠️[Base Layers First]⚠️", text = "Should run BEFORE 'DisplayInfoOnLCD' to insure the layer numbers (used in the M117 and M118 lines) turn out correctly. Check the preview of the Gcode File to insure it is right.").show()

        """
        Begin the real work.
        There are two situations and must be handled slightly diferently.  1) The new combined 'LAYER:0'.  2) The 'Rest of the File'.
        """
        # Insert 'G92 E' lines at the beginning of each layer to insure the E is synced after shuffling layers
        data = self._AdjustELocations(data)

        # Sync the Z between layers
        data = self._AdjustLayer1Height(data)

        # If the bed adhesion is set to 'Raft' then the Z needs additional attention
        if self.raft_enabled:
            data = self._FixHeightWithRaft(data)

        # Append the "extrude from" locations to the 'new_travel_list'
        data = self._ExtrudeFromLocation(data)

        # If rafts are enabled the travel between prints must be 'XY then Z' so any intervening raft(s) don't get hit.
        if self.raft_enabled:
            data = self._SplitTravelMove(data)

        # Strip the temperature lines as they get disordered by the layer shuffling (re-insert below with self._SetTemperatures)
        data = self._StripTemperatureLines(data)

        # Calculate the 'layer_0_total_time' for the new combined layer.  Compute the time it takes for each individual layer to print
        data = self._CalculateTimeDeltas(data)

        # Add the rest of the layer time deltas.
        data = self._RewriteTimeElapsedLines(data)

        # Combine all raft layers and all layer 0's as the new Layer:0
        layer_0_result = self._AssembleLayer0String(data)
        data = layer_0_result[0]
        layer_0_str = layer_0_result[1]

        # Start to alter the layer_0_str
        if not self.raft_enabled:
            new_code = self._FixHeightWithoutRaft(data, layer_0_str)
            data = new_code[0]
            layer_0_str = new_code[1]

        # Go through the new combined LAYER:0 and remove any extraneous Layer:0 lines
        layer_0_str = self._FixLayer0String(layer_0_str)

        # Fix the elapsed times to sync with the layer re-ordering.
        data = self._FixInitLayerTimes(data, layer_0_str)

        # Re-insert the 'Initial Layer Print Temperature' and 'Initial Layer Bed Temperature' in Layer:0.
        layer_0_str = self._SetTemperatures(layer_0_str)

        # Remove the temporary delta time from the layer_0_str elapsed time line
        layer_0_str = self._FixTimeLine(layer_0_str)

        # Replace the original LAYER:0 with the 'layer_0_str'.
        data[2] = layer_0_str

        # Add the extra travel lines between prints
        data = self._AddTravelLines(data)

        # Re-number the layers so the Cura Gcode preview will show as 'One-at-a-Time' mode.
        data = self._RenumberLayers(data)

        # Final check to insure that end-of-layer retractions are matched with start-of-next-layer primes
        data = self._BalanceRetractions(data)

        # Display a message to inform the user of the print_time of the new combined layer_0.
        c_minutes, c_seconds = divmod(self.layer_0_total_time, 60)
        Message(title = "[Print Base Layers First]", text = f"The new 'Combined Initial LAYER:0' will take {round(c_minutes)}min {round(c_seconds)}sec to print.").show()
        return data

    def _PostProcessorOrderWarning(self, criteria):
        '''
        Rules enforced:
        # 1. A reminder message for the user that 'Base Layers First' should really run before 'Display Info On LCD'.
        # 2. Having both 'Raft' and 'PauseAtHeight' enabled is not allowed and the script will exit.
        # 3. 'Base Layers First' must run before 'PauseAtHeight' or retraction/prime pairings may not work out.  The script will exit.
        '''
        pp_data = ""
        scripts_list = Application.getInstance().getGlobalContainerStack().getMetaDataEntry("post_processing_scripts")
        for script_str in scripts_list.split("\n"):
            script_str = script_str.replace(r"\\\n", "\n;  ").replace("\n;  \n;  ", "\n")
            pp_data += str(script_str)
        pp_list = pp_data.split("\n")
        display_info_index = len(pp_list)
        base_layers_first_index = -1
        # Rule #1
        if criteria == "display_info":
            try:
                for index, post_proc in enumerate(pp_list):
                    if "[DisplayInfoOnLCD]" in post_proc:
                        display_info_index = index
                    if "[BaseLayersFirst]" in post_proc:
                        base_layers_first_index = index
                    if display_info_index < base_layers_first_index in post_proc:
                        Message(title = "[Base Layers First]", text = "The script ran - BUT - Any removed/re-ordered layers will confuse 'Display Info on LCD'.  'Base Layers First' really needs to run before 'DisplayInfoOnLCD'.").show()
            except:
                IndexError, ValueError
            if display_info_index < base_layers_first_index:
                return True
            else:
                return False
        elif criteria == "pause_at_height":
            # Rule #2:
            if self.raft_enabled:
                try:
                    for index, post_proc in enumerate(pp_list):
                        if "enable_pause_at_height = True" in post_proc:
                            return True
                except:
                    IndexError, ValueError
                return False
            # Rule #3:
            else:
                try:
                    pause_index = -1
                    base_layers_first_index = -1
                    if "[PauseAtHeight]" in pp_list:
                        pause_index = pp_list.index("[PauseAtHeight]")
                    if "[BaseLayersFirst]" in pp_list:
                        base_layers_first_index = pp_list.index("[BaseLayersFirst]")
                    if ";  enable_pause_at_height = True" in pp_list and ";  base_layers_first_enabled = True" in pp_list:
                        if pause_index < base_layers_first_index:
                            return True
                        else:
                            return False
                except:
                    IndexError, ValueError
                return False

    def _AdjustELocations(self, alt_data):
        # This accounts for the shuffling of the Initial Layer E values
        self.e_list = ["G92 E0", "G92 E0"] # pad with 3 so the initial layer gets handled.
        cur_e_string = "G92 E0"
        self.filament_is_retracted = False
        prev_e_value = 0.0
        for index, layer in enumerate(alt_data):
            if index >= 2:
                self.e_list.append(cur_e_string)
            # Get the first E of a layer
            for line in layer.split("\n"):
                if line.startswith(("G10","G11")):
                    if line.startswith("G10"):
                        self.filament_is_retracted = True
                        cur_e_value -= self.retraction_amount
                    elif line.startswith("G11"):
                        self.filament_is_retracted = False
                        cur_e_value += self.retraction_amount
                    if self.absolute_extrusion:
                        cur_e_string = self._FormatString(f"G92 E{cur_e_value}|{self.filament_is_retracted}")
                    else:
                        cur_e_string = self._FormatString(f"G92 E0|{self.filament_is_retracted}")
                    prev_e_value = cur_e_value
                if line.startswith(("G0 ", "G1 ", "G92 ")) and " E" in line:
                    cur_e_value = self.getValue(line, "E")
                    if cur_e_value is not None and self.absolute_extrusion:
                        if cur_e_value >= prev_e_value:
                            self.filament_is_retracted = False
                        elif cur_e_value < prev_e_value:
                            self.filament_is_retracted = True
                        cur_e_string = self._FormatString(f"G92 E{cur_e_value}|{self.filament_is_retracted}")
                        prev_e_value = cur_e_value
                    elif cur_e_value is not None and not self.absolute_extrusion:
                        if cur_e_value > 0:
                            self.filament_is_retracted = False
                        elif cur_e_value <= 0:
                            self.filament_is_retracted = True
                        cur_e_string = self._FormatString(f"G92 E0|{self.filament_is_retracted}")
                        prev_e_value = 0

        # Make the insertions
        for index, layer in enumerate(alt_data):
            if index < 2:
                continue
            if index > len(self.e_list):
                break
            if ";LAYER:" in alt_data[index]:
                lines = layer.split("\n")
                e_line_to_insert = self._FormatString(self.e_list[index])
                lines.insert(1, e_line_to_insert)
                alt_data[index] = "\n".join(lines)
        return alt_data

    def _AdjustLayer1Height(self, alt_data):
        # This gets the actual Layer:1 height from the move at the end of Layer:0 and copies it to the start of layer:1 to sync the Z.
        for index, layer in enumerate(alt_data):
            if index < 2:
                continue
            if ";LAYER:1\n" in alt_data[index]:
                prev_lines = alt_data[index-1].split("\n")
                prev_lines.reverse()
                for line in prev_lines:
                    if " Z" in line:
                        cur_line_list = alt_data[index].split("\n")
                        cur_line_list.insert(1, self._FormatString(f"{line}; BLF Sync Z"))
                        alt_data[index] = "\n".join(cur_line_list)
                        break
        return alt_data

    def _ExtrudeFromLocation(self, alt_data):
        # The 'extrude from' line of the first-extrusion-of-a-layer is before the layer change and must be copied to the beginning of the next layer so it still relates to the 'extrude to' line after the layers are shuffled.
        prev_x = 0.0
        prev_y = 0.0
        new_travel_line = ""
        for index, layer in enumerate(alt_data):
            if ";LAYER:0" in layer and index + 1 < len(alt_data) and ";LAYER:1\n" in alt_data[index + 1]:
                lines = layer.split("\n")
                lines.reverse()
                for line in lines:
                    if line.startswith("G0 ") and " X" in line and " Y" in line:
                        prev_x = self.getValue(line, "X")
                        prev_y = self.getValue(line, "Y")
                        break
                new_travel_line = self._FormatString(f"G0 F{self.speed_travel} X{prev_x} Y{prev_y}; BLF Sync XY")
                self.new_travel_list.append(new_travel_line)
        return alt_data

    def _SplitTravelMove(self, alt_data):
        # If rafts are enabled then it is possible that a 3 axis direct line travel (that drops in the Z) could smack the nozzle into the raft of a previously printed area. This function splits the travel into an XY move followed by the Z move.
        for index, layer in enumerate(alt_data):
            if index <= 2:
                continue
            lines = layer.split("\n")
            for ddex, line in enumerate(lines):
                if line.startswith("G0 ") and " X" in line and " Y" in line and " Z" in line:
                    xy_move = line.split(" Z")[0]
                    z_move = line.split(" Z")[1].split()[0]
                    lines[ddex] = self._FormatString(f"{xy_move}; BLF XY move\nG0 F{self.speed_z_hop} Z{z_move}; BLF Z move")
                    alt_data[index] = "\n".join(lines)
                    break
        return alt_data

    def _StripTemperatureLines(self, alt_data):
        # The 'initial layer' has been modified and the 'Initial Bed Temp' and 'Initial Print Temp' need to be reinserted.
        indices_to_delete = []
        for index, layer in enumerate(alt_data):
            if index < 2 or index >= len(alt_data)-1:
                continue
            lines = layer.split("\n")
            for ldex, line in enumerate(lines):
                try:
                    if lines[ldex].startswith("M104 S") or lines[ldex].startswith("M109 S") or lines[ldex].startswith("M140"):
                        indices_to_delete.append(ldex)
                except:
                    IndexError
            # Step backwards through the list and delete the temperature lines to avoid skips
            if indices_to_delete != []:
                for ddex in sorted(indices_to_delete, reverse=True):
                    del lines[ddex]
            indices_to_delete = []
            alt_data[index] = "\n".join(lines)
        return alt_data

    def _CalculateTimeDeltas(self, alt_data):
        # Add temporary 'TIME_DELTA' text to the 'TIME_ELAPSED' lines to indicate the 'Print Time' of each individual layer.
        temp_string = ""
        current_time = 0.0
        prev_time = 0.0
        for index, layer in enumerate(alt_data):
            if ";TIME_ELAPSED:" in layer:
                current_time = float(layer.split(";TIME_ELAPSED:")[1].split()[0])
                delta_time = current_time - prev_time
                replacement_string = f";TIME_ELAPSED:{current_time} TIME_DELTA:{delta_time}\n"
                alt_data[index] = re.sub(r";TIME_ELAPSED:(\d.*)\n", replacement_string, layer)
                prev_time = current_time
        for index, layer in enumerate(alt_data):
            if ";LAYER:0" in layer or ";LAYER:-" in layer:
                temp_string += alt_data[index]
        # The 'temp string' will later be the layer_0_str but for now, we just need to grab its new delta time.
        lines = temp_string.split("\n")
        for line in lines:
            if "TIME_DELTA" in line:
                temp_time = float(line.split("TIME_DELTA:")[1].split()[0])
                self.layer_0_total_time += round(temp_time,2)
        return alt_data

    def _RewriteTimeElapsedLines(self, alt_data):
        # After the layers are shuffled, recalculate the 'TIME_ELAPSED' lines to fit the new reality
        layer_0_list = alt_data[2].split("\n")
        for index, layer in enumerate(layer_0_list):
            if ";TIME_ELAPSED:" in layer:
                layer_0_list[index] = f";TIME_ELAPSED:{self.layer_0_total_time:.2f} TIME_DELTA:{self.layer_0_total_time:.2f}"
                alt_data[2] = "\n".join(layer_0_list)
                break
        prev_layer_time = self.layer_0_total_time
        for index, layer in enumerate(alt_data):
            if 2 < index >= len(alt_data)-1:
                continue
            if ";TIME_ELAPSED:" in layer:
                lines = layer.split("\n")
                for tdel, line in enumerate(lines):
                    if ";TIME_ELAPSED:" in line:
                        current_layer_time = float(layer.split(";TIME_ELAPSED:")[1].split()[0])
                        delta_time = current_layer_time - prev_layer_time
                        prev_layer_time = current_layer_time
                alt_data[index] = "\n".join(lines)
        return alt_data

    def _AssembleLayer0String(self, alt_data):
        # Pull any raft layers and the layer:0's and morph them into a single layer that will become the new Initial Layer:0.
        layer_0_str = ""
        self.layer_0_index_list = []
        for index, layer in enumerate(alt_data):
            if ";LAYER:-" in layer or ";LAYER:0" in layer:
                layer_0_str += alt_data[index]
                self.layer_0_index_list.append(index)
        # Sort in descending order to delete from back to front
        for i in sorted(self.layer_0_index_list, reverse=True):
            del alt_data[i]
        # Remove the extraneous TIME_ELAPSED lines from the new layer:0 and leave a single line with the correct time.
        layer_0_list = layer_0_str.split("\n")
        for index, line in enumerate(layer_0_list):
            if ";TIME_ELAPSED:" in line:
                layer_0_list.pop(index)
        new_time_str = f";TIME_ELAPSED:{self.layer_0_total_time:.2f} TIME_DELTA:{self.layer_0_total_time:.2f}\n"
        layer_0_str = "\n".join(layer_0_list)
        layer_0_str += new_time_str
        alt_data.insert(2, layer_0_str)
        return alt_data, layer_0_str

    def _FixLayer0String(self, layer_0_str):
        # Go through the new Initial Layer and fix all the other Time Elapsed lines
        layer_0_list = layer_0_str.split("\n")
        layer_0_index_list = []
        for ldex, line in enumerate(layer_0_list):
            if ";LAYER:0" in layer_0_list[ldex] or ";LAYER:-" in layer_0_list[ldex]:
                layer_0_index_list.append(ldex)
        # Pop the index of the first LAYER:0
        layer_0_index_list.pop(0)
        # Del the other extraneous layer lines
        for i in sorted(layer_0_index_list, reverse=True):
            del layer_0_list[i]
        layer_0_str = "\n".join(layer_0_list)
        return layer_0_str

    def _FixInitLayerTimes(self, alt_data, layer_0_str):
        running_time = self.layer_0_total_time
        layer_0_list = layer_0_str.split("\n")
        for index, layer in enumerate(alt_data):
            if index < 3:
                continue
            lines = layer.split("\n")
            for tdex, line in enumerate(lines):
                if ";TIME_ELAPSED:" in line:
                    delta_time = float(line.split("TIME_DELTA:")[1].split()[0].strip())
                    running_time += delta_time
                    new_time_line = f";TIME_ELAPSED:{running_time:.2f}"
                    lines[tdex] = new_time_line
                    alt_data[index] = "\n".join(lines)
        return alt_data

    def _AddTravelLines(self, alt_data):
        # Insert the lateral move line and the vertical move line at the start of each 'LAYER:1'
        count = 0
        for num, layer in enumerate(alt_data):
            if ";LAYER:1\n" in layer:
                lines = alt_data[num].split("\n")
                lines.insert(1, f"{self.new_travel_list[count]}")
                count += 1
                alt_data[num] = "\n".join(lines)
        return alt_data

    def _RenumberLayers(self, alt_data):
        # Renumber so the Cura preview will correctly show in 'One-at-a-Time' mode when the Gcode is opened to preview
        consecutive_lay_num = 0
        for num, layer in enumerate(alt_data):
            lines = layer.split("\n")
            for index, line in enumerate(lines):
                if ";LAYER:" in line:
                    lines[index] = f";LAYER:{consecutive_lay_num}"
                    consecutive_lay_num += 1
            alt_data[num] = "\n".join(lines)

        # Add a comment to the Layer:0 line
        replacement_str = ";LAYER:0\n;    layer_0 combined; BLF Combined layer (all LAYER_0's"
        if self.raft_enabled:
            replacement_str += " and raft layers)\n"
        else:
            replacement_str += ")\n"
        alt_data[2] = alt_data[2].replace(";LAYER:0\n", self._FormatString(replacement_str))
        return alt_data

    def _SetTemperatures(self, layer_0_str):
        # The layer temperatures are re-inserted here
        layer_0_list = layer_0_str.split("\n")
        init_insertion_string = ""
        main_insertion_string = ""
        # Don't make the insertion if the firmware is UltiGcode or if temperature control is not enabled

        if not self.UltiGCode and self.machine_nozzle_temp_enabled:
            init_insertion_string += f"M104 S{round(self.matl_print_temp_0)}; BLF Print Temp Initial Layer"
            main_insertion_string += f"M104 S{round(self.matl_print_temp)}; BLF Print Temp"
        if self.has_heated_bed:
            init_insertion_string += f"\nM140 S{round(self.matl_bed_temp_0)}; BLF Bed Temp Initial Layer"
            main_insertion_string += f"\nM140 S{round(self.matl_bed_temp)}; BLF Bed Temp"
        layer_0_list.insert(1, self._FormatString(init_insertion_string))
        layer_0_list.insert(len(layer_0_list)-2, self._FormatString(main_insertion_string))
        layer_0_str = "\n".join(layer_0_list)
        return layer_0_str

    def _FixTimeLine(self, new_layer_0):
        # Fix the TIME_ELAPSED line at the end of new lAYER:0.
        lines = new_layer_0.split("\n")
        for index, line in enumerate(lines):
            if index < 3:
                continue
            if ";LAYER:" in line:
                lines.pop(index)
            if "TIME_DELTA:" in line:
                lines[index] = line.split("TIME_DELTA:")[0].strip()
        new_layer_0 = "\n".join(lines)
        return new_layer_0

    def _FixHeightWithRaft(self, alt_data):
        # When Raft is enabled the top can vary and consequently each LAYER:1 Z height must be adjusted prior to shuffling layers
        for index, layer in enumerate(alt_data):
            if index < 2:
                continue
            if index >= len(alt_data)-2:
                break
            # When raft is enabled, the layer-of-interest is always the one containing "Layer Count"
            if re.search(";LAYER_COUNT:", layer) is not None:
                lines = layer.split("\n")
                for lineindex, line in enumerate(lines):
                    if ";TIME_ELAPSED:" in line:
                        # Search from the end of the layer back to the Time Elapsed line.  If there is a drop to Initial Layer Height then comment the line out so the nozzle doesn't drop below the top of the raft.
                        for num in range(len(lines) - 1, lineindex + 1, -1):
                            if re.search(f"M204 S{self.max_accel_z}\nG0 F{self.speed_z_hop} Z(\d.+)", layer) is not None:
                                if lines[num-1] == f"M204 S{self.max_accel_z}":
                                    lines[num] = self._FormatString(f";{lines[num]}; BLF comment")
                                    if lines[num-1] == f"M204 S{self.max_accel_z}":
                                        lines[num-1] = self._FormatString(f";{lines[num-1]}; BLF comment")
                                    alt_data[index] = "\n".join(lines)
                                    break
        return alt_data

    def _FixHeightWithoutRaft(self, alt_data, layer_0_str):
        # When Raft is NOT enabled.
        counter = layer_0_str.count("MESH:NONMESH") - 1
        lines = layer_0_str.split("\n")
        # The posted_hgt is discarded in favor of layer_height except for the last one in the layer_0_str.
        posted_hgt = round(float(self.layer_height_0) + float(self.layer_height),2)
        for lineindex, line in enumerate(lines):
            if "MESH:NONMESH" in line:
                # Search for the Z move to the next layer height.
                for num in range(lineindex + 1, len(lines) - 1):
                    if re.search(f"G0 F{self.speed_z_hop} Z{posted_hgt}", lines[num]) is not None and counter > 0:
                        lines[num] = self._FormatString(f"G0 F{self.speed_z_hop} Z{self.init_layer_height}; BLF Adjust Z")
                        layer_0_str = "\n".join(lines)
                        counter -= 1
                        break
        # The rest of the model changeovers
        for index, layer in enumerate(alt_data):
            start_here = False
            if not ";LAYER_COUNT" in layer:
                continue
            else:
                lines = layer.split("\n")
                lines.reverse()
                for lineindex, line in enumerate(lines):
                    if ";MESH:NONMESH" in line:
                        break
                    if f"G0 F{self.speed_z_hop} Z{self.layer_height_0}" in lines[lineindex]:
                        lines[lineindex] = self._FormatString(f";{line}; BLF comment")
                        if f"M204 S{self.max_accel_z}" in lines[lineindex+1]:
                            lines[lineindex+1] = self._FormatString(f";{lines[lineindex+1]}; BLF comment")
                        break
                lines.reverse()
                alt_data[index] = "\n".join(lines)
        return alt_data, layer_0_str

    def _FormatString(self, any_gcode_str: str):
        # The Gcode should be easy to read.
        temp_lines = any_gcode_str.split("\n")
        gap_len = 0
        for temp_line in temp_lines:
            if ";" in temp_line and not temp_line.startswith(";"):
                if gap_len - len(temp_line.split(";")[0]) + 1 < 0:
                    gap_len = len(temp_line.split(";")[0]) + 1
        if gap_len < 31: gap_len = 31
        for temp_index, temp_line in enumerate(temp_lines):
            if ";" in temp_line and not temp_line.startswith(";"):
                temp_lines[temp_index] = temp_line.replace(temp_line.split(";")[0], temp_line.split(";")[0] + str(
                    " " * (gap_len - len(temp_line.split(";")[0]))), 1)
            # This formats lines that are commented out but contain additional comments (Ex:  ;M420 ; leveling mesh).
            elif temp_line.startswith(";") and ";" in temp_line[1:]:
                temp_lines[temp_index] = temp_line[1:].replace(temp_line[1:].split(";")[0], ";" + temp_line[1:].split(";")[0] + str(" " * (gap_len - 1 - len(temp_line[1:].split(";")[0]))), 1)
        any_gcode_str = "\n".join(temp_lines)
        return any_gcode_str

    def _RenumberOnly(self, alt_data):
        # This insures that the preview will be correct in a gcode viewer
        lay_num = 0
        for index, layer in enumerate(alt_data):
            if ";LAYER:" in layer:
                alt_data[index] = re.sub(";LAYER:(-?\d+)", f";LAYER:{lay_num}", layer)
                lay_num += 1
        return alt_data

    def _BalanceRetractions(self, alt_data):
        '''
        This fixes a condition that arises when the 'Spacing between models' and the 'Retraction Minimum Travel' don't match up after cutting the Gcode apart and splicing it back together.
        Adds either a retraction or prime at the points in the file were there are added G92 E reset lines and the retraction/primes are not paired.
            1. There must not be any 'None-Reset-Unretract' or 'Retract-Reset-None' conditions
            2. They must all be either 'None-Reset-None' or 'Retract-Reset-Unretract'
        '''
        # 1st check is for the layer Change/Model Change code
        for index, layer in enumerate(alt_data):
            if index < 2:
                continue
            existing_line = self.e_list[index]
            prev_layer_list = alt_data[index-1].split("\n")
            # Parse the previous layer in reverse looking for the final 'E' value
            prev_layer_list.reverse()
            retracted = False
            prime = False
            if self.firmware_retraction:
                retract_line = "G10"
                prime_line = "G11"
            else:
                retract_line = f"G1 F{self.retraction_retract_speed} E-{self.retraction_amount}"
                prime_line = f"G1 F{self.retraction_prime_speed} E{self.retraction_amount}"
            for line in prev_layer_list:
                if line[0:3] in ["G1 ", "G2 ", "G3 "] and " E" in line:
                    if not " X" in line and not " Y" in line:
                        retracted = True
                        next_e_move = f"M83 ; BLF Relative extrusion\n{prime_line}; BLF Unretract\n{self.final_extrusion_type}"
                    else:
                        retracted = False
                        next_e_move = f"M83 ; BLF Relative extrusion\n{retract_line}; BLF Retract\n{self.final_extrusion_type}"
                    break
                # If Firmware Retraction is enabled
                if line[0:3] in ["G10","G11"]:
                    if line[0:3] == "G10":
                        retracted = True
                        next_e_move = "G11; BLF Unretract"
                    elif line[0:3] == "G11":
                        retracted = False
                        next_e_move = "G10; BLF Retract"
                    break
            # Get the reset line from the beginning of the current layer and determine if there was a prime
            cur_layer_list = alt_data[index].split("\n")
            for cur_line in cur_layer_list:
                if cur_line.startswith("G92 E") and "|" in cur_line:
                    prime = cur_line.split("|")[1]
                    existing_line = cur_line
                    break
            # Four possible replacement strings
            if retracted and prime == "True":
                e_line = existing_line.split("|")[0] + "; BLF Sync E"
            elif retracted and prime == "False":
                e_line = f"{next_e_move}\n{existing_line.split("|")[0]}; BLF Sync E"
            elif (not retracted) and prime == "True":
                e_line = f"{next_e_move}\n{existing_line.split("|")[0]}; BLF Sync E"
            elif not retracted and prime == "False":
                e_line = existing_line.split("|")[0] + "; BLF Sync E"
            e_line = self._FormatString(e_line)
            alt_data[index] = alt_data[index].replace(existing_line, e_line)

        # 2nd check is the new LAYER:0 (data[2]) which may have multiple G92 reset lines in it
        lines = alt_data[2].split("\n")
        for lineindex, line in enumerate(lines):
            if line.startswith("G92") and ("|T" in line or "|F" in line):
                tempindex = lineindex - 1
                found_it = False
                while not found_it:
                    chk_line = lines[tempindex]
                    if chk_line.startswith(("G1 ", "G2 ", "G3")) and " E" in chk_line and (" X" in chk_line or " Y" in chk_line) or "G11" in chk_line:
                        e_string = "G10" if self.firmware_retraction else f"G1 F{self.retraction_prime_speed} E-{self.retraction_amount}"
                        retracted = False
                        found_it = True
                    elif re.search(r"G1 F(\d+\.\d+|\d+) E(-?\d+\.\d+|-?\d+)$", chk_line) is not None or "G10" in chk_line:
                        e_string = "G11" if self.firmware_retraction else f"G1 F{self.retraction_prime_speed} E{self.retraction_amount}"
                        retracted = True
                        found_it = True
                    tempindex -= 1
                was_retracted = line.split("|")[1]
                was_retracted = True if was_retracted == "True" else False
                # Cut off the True/False and add a retract or prime as required
                retraction_string = line.split("|")[0]
                if retracted and not was_retracted:
                    retraction_string = f"M83 ; BLF Relative extrusion\n{e_string}; BLF Unretract\n{self.final_extrusion_type}\n{retraction_string}"
                if not retracted and was_retracted:
                    retraction_string = f"M83 ; BLF Relative extrusion\n{e_string}; BLF Retract\n{self.final_extrusion_type}\n{retraction_string}"
                lines[lineindex] = self._FormatString(retraction_string + "; BLF Sync E")
        alt_data[2] = "\n".join(lines)
        return alt_data
