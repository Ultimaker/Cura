"""
                                                    "Base Layers First"
                                            a post processor for UltiMaker Cura
                                        by GregValiant (Greg Foresi) November 2026
                                               (original concept by 'EdoFro')
                                     released under the terms of the LGPLv3 or higher.
------------------------------------------------------------------------------------------------------------------------------
    Authored By: GregValiant (Greg Foresi) September of 2026
    This script is strictly for use in 'One-at-a-Time' mode.
    ~ This script will take the ';LAYER:0's' (and any raft layers) of each model and group them into a new single layer.  That group will become ";LAYER:0" and will print completely (in 'All-at-Once' mode) before each separate print is completed in 'One-at-a-Time' mode.
    ~ Please note:  Layers will be moved around and re-ordered.  That might confuse other post processors that are using the Layer Count.  The layers will also be renumbered so the Cura Preview of the Gcode file will be correct.

    Rules:
    * Because this is a post-processor; You must slice and save the Gcode.  Then open the Gcode file in Cura for the valid preview of how the file will actually print.
    * This script requires 'Print Sequence' == 'One at a Time'
    * If you have 'DisplayInfoOnLCD' enabled then you are advised to run this script prior to it so that DisplayInfo will catch the elapsed times and the layer numbers correctly.
    * There might be conflicts with other post processors.  I did what I could to debug, but there are a lot of options within Cura and you will need to look closely to make sure things work as you expect.  Using 'Pause At Height' with 'Rafts' enabled is not allowed.  The layer numbers didn't want to work out.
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
                    "description": "'Base Layers 1st' will shuffle the 'Initial Layers' of a One-at-a-Time file so that all the Layer:0s (and any raft layers) print first.  'Renumber Only' will simply renumber the layers so the file will preview as an 'One-at-a-Time' file.  Either option allows the Gcode to preview correctly in Cura.",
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
                Logger.info(f"\n\n[Base Layers First] already post processed.\n")
                return data
            if ";LAYER:" in layer:
                break

        # Define the global_stack and pull the settings from the active extruder.
        self.global_stack = Application.getInstance().getGlobalContainerStack()
        # Multi-extruder printers may only have a single extruder enabled to use 'One-at-a-Time' print sequence.
        self.extruder = [extruder for extruder in self.global_stack.extruderList if extruder.isEnabled]
        # Get the extruder count
        extruder_count = self.global_stack.getProperty("machine_extruder_count", "value")
        # Find the enabled extruder.
        for num in range(0, extruder_count):
            if self.extruder[num].isEnabled:
                self.active_extruder = num
                break

        # Find out if the bed adhesion is 'raft'.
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
            Logger.info("[Base Layers First] Did NOT run. Print Sequence must be set to 'One at a Time'.")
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
        if "UltiGCode" in self.global_stack.getProperty("machine_gcode_flavor", "value"):
            self.UltiGCode = True
        else:
            self.UltiGCode = False
        self.machine_nozzle_temp_enabled = self.global_stack.getProperty("machine_nozzle_temp_enabled", "value")
        absolute_extrusion = not bool(self.global_stack.getProperty("relative_extrusion", "value"))

        # A check to insure the user knows that 'Raft' combined with 'PauseAtHeight' doesn't work.  The script will exit.
        criteria = "pause_at_height"
        if self.raft_enabled:
            if self._PostProcessorOrderWarning(criteria):
                Logger.info("\n[Base Layers First] Did NOT run. Both 'Raft' AND 'PauseAtHeight' are enabled.\n")
                Message(title = "🚫[Base Layers First]🚫", text = "Cannot be used when both 'Raft' and 'PauseAtHeight' are enabled. The script did not run.").show()
                return data

        # A warning to insure that the user knows 'Base Layers First' should run before 'DisplayInfoOnLCD'
        criteria = "display_info"
        if self._PostProcessorOrderWarning(criteria):
            Message(title = "⚠️[Base Layers First]⚠️", text = "Should run BEFORE 'DisplayInfoOnLCD' to insure the layer numbers (used in the M117 and M118 lines) turn out correctly. Check the preview of the Gcode File to insure it is right.").show()

        """ Begin the real work """
        # When using Absolute Extrusion - insert 'G92 E' lines at the beginning of each layer to insure the E will stay synced when the layers are shuffled.
        if absolute_extrusion:
            data = self._AdjustELocations(data)

        # If adaptive layers are enabled the Layer:1 Height might vary for each model.  This syncs the Z.
        data = self._AdjustLayer1Height(data)

        # If the bed adhesion is set to 'Raft' then the Z needs to be synced.
        if self.raft_enabled:
            data = self._FixHeightWithRaft(data)

        # Add the "extrude from" location to each portion of the new layer:0 to insure continuity
        data = self._ExtrudeFromLocation(data)

        # If rafts are enabled the travel between prints must be 'XY then Z' so any intervening raft(s) don't get hit.
        if self.raft_enabled:
            data = self._SplitTravelMove(data)

        # Strip the temperature lines as they get disordered by the layer shuffling (re-insert below with self._SetTemperatures)
        data = self._StripTemperatureLines(data)

        # Calculate the 'layer_0_total_time' for the new combined layer.  Compute the time it takes for each individual layer to print.
        data = self._CalculateTimeDeltas(data)

        # Add the rest of the layer time deltas.
        data = self._RewriteTimeElapsedLines(data)

        # Combine all raft layers and all layer 0's as the new Layer:0
        layer_0_result = self._AssembleLayer0String(data)
        data = layer_0_result[0]
        layer_0_str = layer_0_result[1]

        # This goes here because it has to run after the layer_0_str is defined.
        if not self.raft_enabled:
            new_code = self._FixHeightWithoutRaft(data, layer_0_str)
            data = new_code[0]
            layer_0_str = new_code[1]

        # Go through the new combined LAYER:0 and remove any extraneous Layer:0 lines.
        new_code = self._FixLayer0String(data, layer_0_str)
        data = new_code[0]
        layer_0_str = new_code[1]

        # Fix the elapsed times to sync with the layer re-ordering.
        data = self._FixInitLayerTimes(data, layer_0_str)

        # Re-insert the 'Initial Layer Print Temperature' and 'Initial Layer Bed Temperature' in Layer:0.
        layer_0_str = self._SetTemperatures(layer_0_str)

        # Replace the original LAYER:0 with the 'layer_0_str'.
        data[2] = layer_0_str

        # Remove the temporary delta time from the layer:0 elapsed time line
        data[2] = self._FixTimeLine(data[2])

        # Add the extra travel lines between prints
        data = self._AddTravelLines(data)

        # Re-number the layers so the Cura preview will show as 'One-at-a-Time' mode.
        data = self._RenumberLayers(data)

        # Display a message to inform the user of the print_time of the new combined layer_0.
        c_minutes, c_seconds = divmod(self.layer_0_total_time, 60)
        Message(title = "[Print Base Layers First]", text = f"The new 'Combined Initial LAYER:0' will take {round(c_minutes)}min {round(c_seconds)}sec to print.").show()
        return data

    def _PostProcessorOrderWarning(self, criteria):
        # 1. This puts up a reminder message for the user that 'Base Layers First' should really run before 'Display Info On LCD'.
        # 2. Having both 'Raft' and 'PauseAtHeight' enabled is not allowed.

        pp_data = ""
        scripts_list = Application.getInstance().getGlobalContainerStack().getMetaDataEntry("post_processing_scripts")
        for script_str in scripts_list.split("\n"):
            script_str = script_str.replace(r"\\\n", "\n;  ").replace("\n;  \n;  ", "\n")
            pp_data += str(script_str)
        pp_list = pp_data.split("\n")
        display_info_index = len(pp_list)
        base_layers_first_index = -1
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
            try:
                for index, post_proc in enumerate(pp_list):
                    if "enable_pause_at_height = True" in post_proc:
                        return True
            except:
                IndexError, ValueError
            return False

    def _AdjustELocations(self, alt_data):
        # This accounts for the shuffling of the Initial Layer E values when in Absolute Extrusion mode.
        # Pad the list so the e_list indices match the layers in data
        e_list = ["G92 E0", "G92 E0"] # pad with 3 so the initial layer gets handled.
        cur_e_string = "G92 E0"
        for index, layer in enumerate(alt_data):
            if index >= 2:
                e_list.append(cur_e_string)
            for line in layer.split("\n"):
                if line.startswith(("G0 ", "G1 ", "G92 ")) and " E" in line:
                    cur_e_value = self.getValue(line, "E")
                    if cur_e_value is not None:
                        cur_e_string = self._FormatString(f"G92 E{cur_e_value}; BLF Sync E")
        # Make the insertions
        for index, layer in enumerate(alt_data):
            if index < 2:
                continue
            if index > len(e_list):
                break
            if ";LAYER:" in alt_data[index]:
                lines = layer.split("\n")
                lines.insert(1, e_list[index])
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
                # Break when 'Pause' code is encountered so the temperature lines are not removed.
                if ";TYPE:CUSTOM" in line:
                    break
                try:
                    if lines[ldex].startswith("M104 S") or lines[ldex].startswith("M109 S") or lines[ldex].startswith("M140"):
                        indices_to_delete.append(ldex)
                    if ";LAYER_COUNT:" in line:
                        lines[ldex] = self._FormatString(f"M104 S{round(self.matl_print_temp)}; BLF Print Temp\n") + line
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
        # Remove all the existing TIME_ELAPSED lines from the new layer:0 and replace with a single line with the new print time.
        layer_0_list = layer_0_str.split("\n")
        for index, line in enumerate(layer_0_list):
            if ";TIME_ELAPSED:" in line:
                layer_0_list.pop(index)
        new_time_str = f";TIME_ELAPSED:{self.layer_0_total_time:.2f} TIME_DELTA:{self.layer_0_total_time:.2f}\n"
        layer_0_str = "\n".join(layer_0_list)
        layer_0_str += new_time_str
        alt_data.insert(2, layer_0_str)
        return alt_data, layer_0_str

    def _FixLayer0String(self, alt_data, layer_0_str):
        # Go through the new Initial Layer and fix all the other Time Elapsed lines
        start_now = False
        add_z_move = False
        layer_0_list = layer_0_str.split("\n")
        for ldex, line in enumerate(layer_0_list):
            if (";LAYER:0" in line or ";LAYER:-" in line) and start_now:
                if self.raft_enabled:
                    layer_0_list.pop(ldex)
            if ";TYPE:" in line and add_z_move:
                layer_0_list[ldex-1] += "\n" + self._FormatString(f"G1 F{self.speed_z_hop} Z{self.layer_height_0}; BLF Adjust Z to initial layer height")
                add_z_move = False
            # Leave the first occurence of a ';LAYER:' line but remove the rest from the 'layer_0_str'.
            if ";LAYER:0" in line or ";LAYER:-" in line:
                start_now = True
                add_z_move = True
            layer_0_str = "\n".join(layer_0_list)
        return alt_data, layer_0_str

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
        replacement_str = ";LAYER:0\n;    layer_0 is now a ; BLF Combined layer (all LAYER:0's"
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
        # Don't make the insertion if the firmware is UltiGcode or if temperature is not enabled
        if not self.UltiGCode and self.machine_nozzle_temp_enabled:
            init_insertion_string = f"M104 S{round(self.matl_print_temp_0)}; BLF Print Temp Initial Layer"
            main_insertion_string = f"M104 S{round(self.matl_print_temp)}; BLF Print Temp"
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
                        lines[num] = self._FormatString(f"G0 F{self.speed_z_hop} Z{self.layer_height_0}; BLF Adjust Z")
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
        # I like when things are neat and lined up.  Makes the Gcode easier to read.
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
        lay_num = 0
        for index, layer in enumerate(alt_data):
            if ";LAYER:" in layer:
                alt_data[index] = re.sub(";LAYER:(-?\d+)", f";LAYER:{lay_num}", layer)
                lay_num += 1
        return alt_data