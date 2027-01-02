# Copyright (c) 2018 Ultimaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.

import json
import math
import os
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from PyQt6.QtCore import QObject, pyqtSignal, pyqtProperty, pyqtSlot, QTimer

from UM.Logger import Logger
from UM.Qt.Duration import Duration, DurationFormat
from UM.Scene.Iterator.DepthFirstIterator import DepthFirstIterator
from UM.Scene.SceneNode import SceneNode
from UM.i18n import i18nCatalog
from UM.MimeTypeDatabase import MimeTypeDatabase, MimeTypeNotFoundError
from UM.OutputDevice.OutputDevice import OutputDevice
from UM.OutputDevice.ProjectOutputDevice import ProjectOutputDevice

if TYPE_CHECKING:
    from cura.CuraApplication import CuraApplication

catalog = i18nCatalog("cura")


class PrintInformation(QObject):
    """A class for processing the print times per build plate and managing the job name

    This class also combines the current machine name and the filename of the first loaded mesh into a job name.
    This job name is requested by the JobSpecs qml file.
    """


    UNTITLED_JOB_NAME = "Untitled"

    def __init__(self, application: "CuraApplication", parent = None) -> None:
        super().__init__(parent)
        self._application = application

        self.initializeCuraMessagePrintTimeProperties()

        self.slice_uuid: Optional[str] = None

        self._pre_sliced = False

        self._user_time_estimation_adjusted = False

        self._backend = self._application.getBackend()
        if self._backend:
            self._backend.printDurationMessage.connect(self._onPrintDurationMessage)
            self._backend.initialExtruderMessage.connect(self._onInitialExtruderMessage)

        self._application.getController().getScene().sceneChanged.connect(self._onSceneChangedDelayed)

        global_stack = self._application.getGlobalContainerStack()
        nb_extruders = 1 if global_stack is None else len(global_stack.extruderList)

        # Indexed by build plate number
        self._material_lengths: Dict[int, List[float]] = {}
        self._material_weights: Dict[int, List[float]] = {}
        self._material_costs: Dict[int, List[float]] = {}
        self._material_names: Dict[int, List[str]] = {}

        # Totals of the latest and the preceding completed manual slice, kept while results are invalidated.
        self._latest_slice_totals: Dict[int, Dict[str, float]] = {}
        self._previous_slice_totals: Dict[int, Dict[str, float]] = {}
        self._slice_totals_printer = global_stack

        self._change_timer = QTimer()
        self._change_timer.setInterval(100)
        self._change_timer.setSingleShot(True)
        self._change_timer.timeout.connect(self._onSceneChanged)

        self._is_user_specified_job_name = False
        self._base_name = ""
        self._abbr_machine = ""
        self._job_name = ""
        self._active_build_plate = 0
        self._initial_extruder_nr: int = 0
        self._initVariablesByBuildPlate(self._active_build_plate)

        self._multi_build_plate_model = self._application.getMultiBuildPlateModel()

        self._application.globalContainerStackChanged.connect(self._updateJobName)
        self._application.globalContainerStackChanged.connect(self.setToZeroPrintInformation)
        self._application.fileLoaded.connect(self.setBaseName)
        self._application.workspaceLoaded.connect(self.setProjectName)
        self._application.globalContainerStackChanged.connect(self._onGlobalContainerStackChanged)
        self._application.getOperationStack().changed.connect(self._onOperationStackChanged)
        self._application.getPreferences().preferenceChanged.connect(self._onPreferenceChanged)
        self._application.getOutputDeviceManager().writeStarted.connect(self._onOutputStart)

        self._multi_build_plate_model.activeBuildPlateChanged.connect(self._onActiveBuildPlateChanged)
        self._material_lengths = {0: [0.0 for index in range(nb_extruders)]}
        self._material_weights = {0: [0.0 for index in range(nb_extruders)]}
        self._material_costs = {0: [0.0 for index in range(nb_extruders)]}
        self._material_names = {0: ['' for index in range(nb_extruders)]}

    def initializeCuraMessagePrintTimeProperties(self) -> None:
        self._current_print_time = {}  # type: Dict[int, Duration]

        self._print_time_message_translations = {
            "inset_0": catalog.i18nc("@tooltip", "Outer Wall"),
            "inset_x": catalog.i18nc("@tooltip", "Inner Walls"),
            "skin": catalog.i18nc("@tooltip", "Skin"),
            "infill": catalog.i18nc("@tooltip", "Infill"),
            "support_infill": catalog.i18nc("@tooltip", "Support Infill"),
            "support_interface": catalog.i18nc("@tooltip", "Support Interface"),
            "support": catalog.i18nc("@tooltip", "Support"),
            "skirt": catalog.i18nc("@tooltip", "Skirt"),
            "prime_tower": catalog.i18nc("@tooltip", "Prime Tower"),
            "travel": catalog.i18nc("@tooltip", "Travel"),
            "retract": catalog.i18nc("@tooltip", "Retractions"),
            "none": catalog.i18nc("@tooltip", "Other")
        }

        self._print_times_per_feature = {}  # type: Dict[int, Dict[str, Duration]]

    def _initPrintTimesPerFeature(self, build_plate_number: int) -> None:
        # Full fill message values using keys from _print_time_message_translations
        self._print_times_per_feature[build_plate_number] = {}
        for key in self._print_time_message_translations.keys():
            self._print_times_per_feature[build_plate_number][key] = Duration(None, self)

    def _initVariablesByBuildPlate(self, build_plate_number: int) -> None:
        if build_plate_number not in self._print_times_per_feature:
            self._initPrintTimesPerFeature(build_plate_number)
        if self._active_build_plate not in self._material_lengths:
            self._material_lengths[self._active_build_plate] = []
        if self._active_build_plate not in self._material_weights:
            self._material_weights[self._active_build_plate] = []
        if self._active_build_plate not in self._material_costs:
            self._material_costs[self._active_build_plate] = []
        if self._active_build_plate not in self._material_names:
            self._material_names[self._active_build_plate] = []
        if self._active_build_plate not in self._current_print_time:
            self._current_print_time[self._active_build_plate] = Duration(parent = self)

    currentPrintTimeChanged = pyqtSignal()

    preSlicedChanged = pyqtSignal()

    @pyqtProperty(bool, notify=preSlicedChanged)
    def preSliced(self) -> bool:
        return self._pre_sliced

    userTimeAdjustedChanged = pyqtSignal()

    @pyqtProperty(bool, notify=userTimeAdjustedChanged)
    def userTimeAdjusted(self) -> bool:
        return self._user_time_estimation_adjusted

    def setPreSliced(self, pre_sliced: bool) -> None:
        if self._pre_sliced != pre_sliced:
            self._pre_sliced = pre_sliced
            self._updateJobName()
            self.preSlicedChanged.emit()

    @pyqtProperty(QObject, notify = currentPrintTimeChanged)
    def currentPrintTime(self) -> Duration:
        return self._current_print_time[self._active_build_plate]

    materialLengthsChanged = pyqtSignal()

    @pyqtProperty("QVariantList", notify = materialLengthsChanged)
    def materialLengths(self):
        return self._material_lengths[self._active_build_plate]

    materialWeightsChanged = pyqtSignal()

    @pyqtProperty("QVariantList", notify = materialWeightsChanged)
    def materialWeights(self):
        return self._material_weights[self._active_build_plate]

    materialCostsChanged = pyqtSignal()

    @pyqtProperty("QVariantList", notify = materialCostsChanged)
    def materialCosts(self):
        return self._material_costs[self._active_build_plate]

    materialNamesChanged = pyqtSignal()

    @pyqtProperty("QVariantList", notify = materialNamesChanged)
    def materialNames(self):
        return self._material_names[self._active_build_plate]

    sliceComparisonChanged = pyqtSignal()

    @pyqtProperty("QVariantMap", notify = sliceComparisonChanged)
    def sliceComparison(self) -> Dict[str, Any]:
        """Formatted totals of the previous manual slice and the changes since then.

        Empty if there is nothing to compare or if automatic slicing is enabled.
        Each row holds "previous", "change" and "direction" (-1, 0 or 1).
        """
        current = self._latest_slice_totals.get(self._active_build_plate)
        previous = self._previous_slice_totals.get(self._active_build_plate)
        if current is None or previous is None or int(self.currentPrintTime) <= 0 or self._isAutoSliceEnabled():
            return {}

        # Compare whole minutes and grams in the panel, since that is the precision shown there.
        minutes_change = int(current["time"] - previous["time"]) // 60
        grams_change = int(current["grams"] - previous["grams"])
        weight_change = round(current["weight"] - previous["weight"], 1)
        length_change = round(current["length"] - previous["length"], 2)

        def grams(value: Any) -> str:
            return catalog.i18nc("@label g for grams", "{0}g", value)

        def meters(value: Any) -> str:
            return catalog.i18nc("@label m for meter", "{0}m", value)

        comparison = {
            "panelTime": self._createComparisonRow(
                Duration(int(previous["time"])).getDisplayString(DurationFormat.Format.Long),
                self._formatMinutesChange(minutes_change), minutes_change),
            "panelWeight": self._createComparisonRow(
                grams(int(previous["grams"])), grams(self._formatChange(grams_change, 0)), grams_change),
            "time": self._createComparisonRow(
                self._formatHoursMinutes(int(previous["time"]) // 60),
                self._getSign(minutes_change) + self._formatHoursMinutes(abs(minutes_change)), minutes_change),
            "weight": self._createComparisonRow(
                grams("%.1f" % previous["weight"]), grams(self._formatChange(weight_change, 1)), weight_change),
            "length": self._createComparisonRow(
                meters("%.2f" % previous["length"]), meters(self._formatChange(length_change, 2)), length_change),
        }

        if previous["cost"] > 0 and current["cost"] > 0:
            currency = self._application.getPreferences().getValue("cura/currency")
            cost_change = round(current["cost"] - previous["cost"], 2)
            comparison["cost"] = self._createComparisonRow(
                "%s %.2f" % (currency, previous["cost"]), self._formatChange(cost_change, 2, currency + " "), cost_change)
        return comparison

    @staticmethod
    def _createComparisonRow(previous: str, change: str, difference: float) -> Dict[str, Any]:
        direction = 1 if difference > 0 else -1 if difference < 0 else 0
        return {"previous": previous, "change": change, "direction": direction}

    @staticmethod
    def _getSign(change: float) -> str:
        return "+" if change > 0 else "-" if change < 0 else ""

    def _formatChange(self, change: float, decimals: int, prefix: str = "") -> str:
        rounded = round(change, decimals)
        return "%s%s%.*f" % (self._getSign(rounded), prefix, decimals, abs(rounded))

    @staticmethod
    def _formatHoursMinutes(minutes: int) -> str:
        return "%02d:%02d" % divmod(minutes, 60)

    def _formatMinutesChange(self, change: int) -> str:
        days, minutes = divmod(abs(change), 24 * 60)
        hours, minutes = divmod(minutes, 60)
        if days > 0:
            text = catalog.i18nc("@label Short days-hours-minutes format. {0} is days, {1} is hours, {2} is minutes",
                                 "{0}d {1}h {2}m", days, hours, minutes)
        elif hours > 0:
            text = catalog.i18nc("@label Short hours-minutes format. {0} is hours, {1} is minutes", "{0}h {1}m", hours, minutes)
        else:
            text = catalog.i18nc("@label Short minutes format. {0} is minutes", "{0}m", minutes)
        return self._getSign(change) + text

    def _recordSliceTotals(self, build_plate_number: int, material_lengths: List[float],
                           material_weights: List[float], material_costs: List[float]) -> None:
        total_time = int(self._current_print_time[build_plate_number])
        if total_time > 0 and not self._isAutoSliceEnabled():
            used = [index for index, length in enumerate(material_lengths) if length > 0]
            if build_plate_number in self._latest_slice_totals:
                self._previous_slice_totals[build_plate_number] = self._latest_slice_totals[build_plate_number]

            # Store the totals at the precision they are displayed with, so each change matches the difference shown.
            self._latest_slice_totals[build_plate_number] = {
                "time": total_time // 60 * 60,
                "grams": sum(math.floor(material_weights[index] + 0.5) for index in used),
                "length": float("%.2f" % sum(material_lengths[index] for index in used)),
                "weight": float("%.1f" % sum(material_weights[index] for index in used)),
                "cost": float("%.2f" % sum(material_costs[index] for index in used if index < len(material_costs))),
            }
        self.sliceComparisonChanged.emit()

    def clearSliceComparison(self) -> None:
        self._latest_slice_totals.clear()
        self._previous_slice_totals.clear()
        self.sliceComparisonChanged.emit()

    def _onGlobalContainerStackChanged(self) -> None:
        # The signal is also emitted for the same printer, for instance after painting a model with another material.
        global_stack = self._application.getGlobalContainerStack()
        if global_stack is not self._slice_totals_printer:
            self._slice_totals_printer = global_stack
            self.clearSliceComparison()

    def _onOperationStackChanged(self) -> None:
        # Don't rely on platformActivity: its update is delayed, so it misses a build plate that is filled again soon.
        root = self._application.getController().getScene().getRoot()
        if not any(node.callDecoration("isSliceable") for node in DepthFirstIterator(root)):
            self.clearSliceComparison()

    def _isAutoSliceEnabled(self) -> bool:
        return bool(self._application.getPreferences().getValue("general/auto_slice"))

    def _onPreferenceChanged(self, preference: str) -> None:
        if preference == "general/auto_slice":
            self.clearSliceComparison()

    #   Get all print times (by feature) of the active buildplate.
    def printTimes(self) -> Dict[str, Duration]:
        return self._print_times_per_feature[self._active_build_plate]

    def initialExtruderNr(self) -> int:
        return self._initial_extruder_nr

    def _getTimeEstimationFactor(self) -> Optional[float]:
        """Returns the time estimation factor as set by the user in the machine settings, or None if not set.
        If a factor is found and differs from 1.0 (100%), the userTimeAdjusted property is set to True.
        This factor is used to adjust the estimated print time received from the backend.
        Note that the factor is converted from percentage to decimal (e.g., 80% becomes 0.8).
        """
        global_stack = self._application.getGlobalContainerStack()
        if global_stack is None:
            self._resetUserTimeAdjustment()
            return None

        factor_value = global_stack.getProperty("machine_time_estimation_factor", "value")
        if factor_value is None:
            self._resetUserTimeAdjustment()
            return None

        try:
            factor = float(factor_value) / 100.0
        except (ValueError, TypeError):
            Logger.warning(f"Invalid time estimation factor value: {factor_value}")
            self._resetUserTimeAdjustment()
            return None

        # Check if factor is significantly different from 1.0 to avoid floating point precision issues
        if abs(factor - 1.0) > 1e-6:
            self._setUserTimeAdjustment(True)
            return factor
        
        self._resetUserTimeAdjustment()
        return None

    def _setUserTimeAdjustment(self, adjusted: bool) -> None:
        """Sets the user time adjustment state and emits signal if changed."""
        if self._user_time_estimation_adjusted != adjusted:
            self._user_time_estimation_adjusted = adjusted
            self.userTimeAdjustedChanged.emit()

    def _resetUserTimeAdjustment(self) -> None:
        """Resets the user time adjustment state to False."""
        self._setUserTimeAdjustment(False)

    def _onPrintDurationMessage(self,
                                build_plate_number: int,
                                print_times_per_feature: Dict[str, int],
                                material_amounts: List[float],
                                material_lengths: List[float],
                                material_weights: List[float],
                                material_costs: List[float],
                                material_names: List[str]) -> None:
        self._updateTotalPrintTimePerFeature(build_plate_number, print_times_per_feature)
        self.currentPrintTimeChanged.emit()

        self._material_lengths[build_plate_number] = material_lengths
        self._material_weights[build_plate_number] = material_weights
        self._material_costs[build_plate_number] = material_costs
        self._material_names[build_plate_number] = material_names

        self.materialLengthsChanged.emit()
        self.materialWeightsChanged.emit()
        self.materialCostsChanged.emit()
        self.materialNamesChanged.emit()

        self._recordSliceTotals(build_plate_number, material_lengths, material_weights, material_costs)

    def _onInitialExtruderMessage(self, initial_extruder_nr: int) -> None:
        self._initial_extruder_nr = initial_extruder_nr

    def _updateTotalPrintTimePerFeature(self, build_plate_number: int, print_times_per_feature: Dict[str, int]) -> None:
        total_estimated_time = 0
        time_estimation_factor = self._getTimeEstimationFactor()

        if build_plate_number not in self._print_times_per_feature:
            self._initPrintTimesPerFeature(build_plate_number)

        for feature, time in print_times_per_feature.items():
            if feature not in self._print_times_per_feature[build_plate_number]:
                self._print_times_per_feature[build_plate_number][feature] = Duration(parent=self)
            duration = self._print_times_per_feature[build_plate_number][feature]

            if time != time:  # Check for NaN. Engine can sometimes give us weird values.
                duration.setDuration(0)
                Logger.warning("Received NaN for print duration message")
                continue

            if time_estimation_factor is not None:
                time = int(time * time_estimation_factor)

            total_estimated_time += time
            duration.setDuration(time)

        if build_plate_number not in self._current_print_time:
            self._current_print_time[build_plate_number] = Duration(None, self)
        self._current_print_time[build_plate_number].setDuration(total_estimated_time)

    def _onActiveBuildPlateChanged(self) -> None:
        new_active_build_plate = self._multi_build_plate_model.activeBuildPlate
        if new_active_build_plate != self._active_build_plate:
            self._active_build_plate = new_active_build_plate
            self._updateJobName()

            self._initVariablesByBuildPlate(self._active_build_plate)

            self.materialLengthsChanged.emit()
            self.materialWeightsChanged.emit()
            self.materialCostsChanged.emit()
            self.materialNamesChanged.emit()
            self.currentPrintTimeChanged.emit()
            self.sliceComparisonChanged.emit()

    # Manual override of job name should also set the base name so that when the printer prefix is updated, it the
    # prefix can be added to the manually added name, not the old base name
    @pyqtSlot(str, bool)
    def setJobName(self, name: str, is_user_specified_job_name = False) -> None:
        self._is_user_specified_job_name = is_user_specified_job_name
        self._job_name = name
        self._base_name = name.replace(self._abbr_machine + "_", "")
        if name == "":
            self._is_user_specified_job_name = False
        self.jobNameChanged.emit()

    jobNameChanged = pyqtSignal()

    @pyqtProperty(str, notify = jobNameChanged)
    def jobName(self):
        return self._job_name

    def _updateJobName(self) -> None:
        if self._base_name == "":
            self._job_name = self.UNTITLED_JOB_NAME
            self._is_user_specified_job_name = False
            self._application.getController().getScene().clearMetaData()
            self.jobNameChanged.emit()
            return

        base_name = self._base_name
        self._defineAbbreviatedMachineName()

        # Only update the job name when it's not user-specified.
        if not self._is_user_specified_job_name:
            if self._application.getInstance().getPreferences().getValue("cura/jobname_prefix") and not self._pre_sliced:
                # Don't add abbreviation if it already has the exact same abbreviation.
                if base_name.startswith(self._abbr_machine + "_"):
                    self._job_name = base_name
                else:
                    self._job_name = self._abbr_machine + "_" + base_name
            else:
                self._job_name = base_name

        # In case there are several buildplates, a suffix is attached
        if self._multi_build_plate_model.maxBuildPlate > 0:
            connector = "_#"
            suffix = connector + str(self._active_build_plate + 1)
            if connector in self._job_name:
                self._job_name = self._job_name.split(connector)[0] # get the real name
            if self._active_build_plate != 0:
                self._job_name += suffix

        self.jobNameChanged.emit()

    @pyqtSlot(str)
    def setProjectName(self, name: str) -> None:
        self.setBaseName(name, is_project_file = True)

    baseNameChanged = pyqtSignal()

    def setBaseName(self, base_name: str, is_project_file: bool = False) -> None:
        self._is_user_specified_job_name = False

        # Ensure that we don't use entire path but only filename
        name = os.path.basename(base_name)

        # when a file is opened using the terminal; the filename comes from _onFileLoaded and still contains its
        # extension. This cuts the extension off if necessary.
        check_name = os.path.splitext(name)[0]
        filename_parts = os.path.basename(base_name).split(".")

        # If it's a gcode, also always update the job name
        is_gcode = False
        if len(filename_parts) > 1:
            # Only check the extension(s)
            is_gcode = "gcode" in filename_parts[1:]

        # if this is a profile file, always update the job name
        # name is "" when I first had some meshes and afterwards I deleted them so the naming should start again
        is_empty = check_name == ""
        if is_gcode or is_project_file or (is_empty or (self._base_name == "" and self._base_name != check_name)):
            # Only take the file name part, Note : file name might have 'dot' in name as well

            data = ""
            try:
                mime_type = MimeTypeDatabase.getMimeTypeForFile(name)
                data = mime_type.stripExtension(name)
            except MimeTypeNotFoundError:
                Logger.warning(f"Unsupported Mime Type Database file extension {name}")

            if data is not None and check_name is not None:
                self._base_name = data
            else:
                self._base_name = ""

            # Strip the old "curaproject" extension from the name
            OLD_CURA_PROJECT_EXT = ".curaproject"
            if self._base_name.lower().endswith(OLD_CURA_PROJECT_EXT):
                self._base_name = self._base_name[:len(self._base_name) - len(OLD_CURA_PROJECT_EXT)]

            # CURA-5896 Try to strip extra extensions with an infinite amount of ".curaproject.3mf".
            OLD_CURA_PROJECT_3MF_EXT = ".curaproject.3mf"
            while self._base_name.lower().endswith(OLD_CURA_PROJECT_3MF_EXT):
                self._base_name = self._base_name[:len(self._base_name) - len(OLD_CURA_PROJECT_3MF_EXT)]

            self._updateJobName()

    @pyqtProperty(str, fset = setBaseName, notify = baseNameChanged)
    def baseName(self):
        return self._base_name

    def _defineAbbreviatedMachineName(self) -> None:
        """Creates an abbreviated machine name from the currently active machine name.

        Called each time the global stack is switched.
        """

        global_container_stack = self._application.getGlobalContainerStack()
        if not global_container_stack:
            self._abbr_machine = ""
            return
        active_machine_type_name = global_container_stack.definition.getName()

        self._abbr_machine = self._application.getMachineManager().getAbbreviatedMachineName(active_machine_type_name)

    @pyqtSlot(result = "QVariantMap")
    def getFeaturePrintTimes(self) -> Dict[str, Duration]:
        result = {}
        if self._active_build_plate not in self._print_times_per_feature:
            self._initPrintTimesPerFeature(self._active_build_plate)
        for feature, time in self._print_times_per_feature[self._active_build_plate].items():
            if feature in self._print_time_message_translations:
                result[self._print_time_message_translations[feature]] = time
            else:
                result[feature] = time
        return result

    # Simulate message with zero time duration
    def setToZeroPrintInformation(self, build_plate: Optional[int] = None) -> None:
        if build_plate is None:
            build_plate = self._active_build_plate

        # Construct the 0-time message
        temp_message = {}
        if build_plate not in self._print_times_per_feature:
            self._print_times_per_feature[build_plate] = {}
        for key in self._print_times_per_feature[build_plate].keys():
            temp_message[key] = 0

        self._onPrintDurationMessage(build_plate, temp_message, [0.0], [0.0], [0.0], [0.0], [""])

    def _onSceneChangedDelayed(self, scene_node: SceneNode) -> None:
        # Ignore any changes that are not related to sliceable objects
        if not isinstance(scene_node, SceneNode) \
                or not scene_node.callDecoration("isSliceable") \
                or not scene_node.callDecoration("getBuildPlateNumber") == self._active_build_plate:
            return
        self._change_timer.start()

    def _onSceneChanged(self) -> None:
        """Listen to scene changes to check if we need to reset the print information"""

        self.setToZeroPrintInformation(self._active_build_plate)

    def _onOutputStart(self, output_device: OutputDevice) -> None:
        """If this is a sort of output 'device' (like local or online file storage, rather than a printer),
           the user could have altered the file-name, and thus the project name should be altered as well."""
        if isinstance(output_device, ProjectOutputDevice):
            new_name = output_device.popLastOutputName()
            if new_name is not None:
                self.setJobName(os.path.splitext(os.path.basename(new_name))[0])
