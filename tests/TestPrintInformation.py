# Copyright (c) 2020 Ultimaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.

import functools

from UM.Operations.AddSceneNodeOperation import AddSceneNodeOperation
from UM.Operations.OperationStack import OperationStack
from UM.Operations.RemoveSceneNodeOperation import RemoveSceneNodeOperation
from UM.Qt.Duration import Duration
from UM.Scene.SceneNode import SceneNode
from UM.Signal import Signal
from cura.Scene.SliceableObjectDecorator import SliceableObjectDecorator
from cura.UI import PrintInformation
from cura.Settings.MachineManager import MachineManager

from unittest.mock import MagicMock, patch
from UM.MimeTypeDatabase import MimeTypeDatabase, MimeType


def getPrintInformation(printer_name) -> PrintInformation:

    mock_application = MagicMock(name = "mock_application")
    mocked_preferences = MagicMock(name="mocked_preferences")
    mocked_extruder_stack = MagicMock()
    mocked_extruder_stack.getProperty = MagicMock(return_value = 3)
    mocked_material = MagicMock(name= "mocked material")
    mocked_material.getMetaDataEntry = MagicMock(return_value = "omgzomg")
    mocked_extruder_stack.material = mocked_material

    mock_application.getInstance = MagicMock(return_value = mock_application)
    mocked_preferences.getValue = MagicMock(return_value = '{"omgzomg": {"spool_weight": 10, "spool_cost": 9}}')

    global_container_stack = MagicMock()
    global_container_stack.definition.getName = MagicMock(return_value = printer_name)
    global_container_stack.getProperty = MagicMock(return_value = None)
    mock_application.getGlobalContainerStack = MagicMock(return_value = global_container_stack)
    mock_application.getPreferences = MagicMock(return_value = mocked_preferences)

    multi_build_plate_model = MagicMock()
    multi_build_plate_model.maxBuildPlate = 0
    mock_application.getMultiBuildPlateModel = MagicMock(return_value = multi_build_plate_model)

    # Mock-up the entire machine manager except the function that needs to be tested: getAbbreviatedMachineName
    original_get_abbreviated_name = MachineManager.getAbbreviatedMachineName
    mock_machine_manager = MagicMock()
    mock_machine_manager.getAbbreviatedMachineName = functools.partial(original_get_abbreviated_name, mock_machine_manager)
    mock_application.getMachineManager = MagicMock(return_value = mock_machine_manager)
    with patch("UM.Application.Application.getInstance", MagicMock(return_value = mock_application)):

        with patch("json.loads", lambda x: {}):
            print_information = PrintInformation.PrintInformation(mock_application)

    return print_information


def setup_module():
     MimeTypeDatabase.addMimeType(
        MimeType(
            name = "application/vnd.ms-package.3dmanufacturing-3dmodel+xml",
            comment = "3MF",
            suffixes = ["3mf"]
        )
     )

     MimeTypeDatabase.addMimeType(
         MimeType(
             name = "application/x-cura-gcode-file",
             comment = "Cura G-code File",
             suffixes = ["gcode"]
         )
     )


def test_duration():
    print_information = getPrintInformation("ultimaker")

    feature_print_times = print_information.getFeaturePrintTimes()
    assert int(feature_print_times["Travel"]) == int(Duration(None))

    # Ensure that all print times are zero-ed
    print_information.setToZeroPrintInformation()
    assert int(feature_print_times["Travel"]) == 0

    # Fake a print duration message
    print_information._onPrintDurationMessage(0, {"travel": 20}, [10], [10], [100], [9.99], ["PLA"])

    # We only set a single time, so the total time must be of the same value.
    assert int(print_information.currentPrintTime) == 20

    feature_print_times = print_information.getFeaturePrintTimes()
    assert int(feature_print_times["Travel"]) == 20

    print_information.setToZeroPrintInformation()
    assert int(feature_print_times["Travel"]) == 0


def test_setProjectName():

    print_information = getPrintInformation("ultimaker")

    # Test simple name
    project_name = ["HelloWorld", ".3mf"]
    print_information.setProjectName(project_name[0] + project_name[1])
    assert "UM_" + project_name[0] == print_information._job_name

    # Test the name with one dot
    project_name = ["Hello.World", ".3mf"]
    print_information.setProjectName(project_name[0] + project_name[1])
    assert "UM_" + project_name[0] == print_information._job_name

    # Test the name with two dot
    project_name = ["Hello.World.World", ".3mf"]
    print_information.setProjectName(project_name[0] + project_name[1])
    assert "UM_" + project_name[0] == print_information._job_name

    # Test the name with dot at the beginning
    project_name = [".Hello.World", ".3mf"]
    print_information.setProjectName(project_name[0] + project_name[1])
    assert "UM_" + project_name[0] == print_information._job_name

    # Test the name with underline
    project_name = ["Hello_World", ".3mf"]
    print_information.setProjectName(project_name[0] + project_name[1])
    assert "UM_" + project_name[0] == print_information._job_name

    # Test gcode extension
    project_name = ["Hello_World", ".gcode"]
    print_information.setProjectName(project_name[0] + project_name[1])
    assert "UM_" + project_name[0] == print_information._job_name

    # Test empty project name
    project_name = ["", ""]
    print_information.setProjectName(project_name[0] + project_name[1])
    assert print_information.UNTITLED_JOB_NAME == print_information._job_name

    # Test wrong file extension
    project_name = ["Hello_World", ".test"]
    print_information.setProjectName(project_name[0] + project_name[1])
    assert "UM_" + project_name[0] != print_information._job_name


def test_setJobName():

    print_information = getPrintInformation("ultimaker")

    print_information._abbr_machine = "UM"
    print_information.setJobName("UM_HelloWorld", is_user_specified_job_name = False)


def test_defineAbbreviatedMachineName():
    printer_name = "Test"

    print_information = getPrintInformation(printer_name)

    # Test not ultimaker printer, name suffix should have first letter from the printer name
    project_name = ["HelloWorld", ".3mf"]
    print_information.setProjectName(project_name[0] + project_name[1])
    assert printer_name[0] + "_" + project_name[0] == print_information._job_name


def getPrintInformationWithPreferences(preferences):
    print_information = getPrintInformation("ultimaker")
    print_information._application.getPreferences().getValue.side_effect = preferences.get
    return print_information


def sliceWith(print_information, seconds, weight, length, cost = 0.0):
    print_information._onPrintDurationMessage(0, {"travel": seconds}, [10], [length], [weight], [cost], ["PLA"])


def test_sliceComparison():
    print_information = getPrintInformationWithPreferences({"cura/currency": "€", "general/auto_slice": False})

    sliceWith(print_information, 3600, 20.2, 6.5, 0.5)
    assert print_information.sliceComparison == {}

    # Invalidating the result must not lose the previous slice.
    print_information._onPrintDurationMessage(0, {}, [], [], [], [], [])
    print_information.setToZeroPrintInformation()
    sliceWith(print_information, 3600 + 750, 24.5, 8.0, 0.75)

    assert print_information.sliceComparison == {
        "panelTime": {"previous": "1 hour 0 minutes", "change": "+12m", "direction": 1},
        "panelWeight": {"previous": "20g", "change": "+5g", "direction": 1},
        "time": {"previous": "01:00", "change": "+00:12", "direction": 1},
        "weight": {"previous": "20.2g", "change": "+4.3g", "direction": 1},
        "length": {"previous": "6.50m", "change": "+1.50m", "direction": 1},
        "cost": {"previous": "€ 0.50", "change": "+€ 0.25", "direction": 1},
    }

    sliceWith(print_information, 3600 + 740, 24.4, 8.0)
    comparison = print_information.sliceComparison
    assert comparison["panelTime"]["change"] == "0m"
    assert comparison["panelWeight"] == {"previous": "25g", "change": "-1g", "direction": -1}
    assert comparison["length"]["direction"] == 0
    assert "cost" not in comparison

    # The user's time estimation factor applies to the comparison as well.
    print_information._application.getGlobalContainerStack().getProperty.return_value = 200
    sliceWith(print_information, 3600 + 720 + 43200, 24.4, 8.0)
    assert print_information.sliceComparison["panelTime"]["change"] == "+1d 1h 12m"

    print_information.setToZeroPrintInformation()
    assert print_information.sliceComparison == {}


def test_sliceComparisonReset():
    print_information = getPrintInformationWithPreferences({"cura/currency": "€", "general/auto_slice": False})
    application = print_information._application

    def isForgotten():
        sliceWith(print_information, 600, 5.0, 1.0)
        forgotten = print_information.sliceComparison == {}
        sliceWith(print_information, 900, 6.0, 1.2)
        assert print_information.sliceComparison != {}
        return forgotten

    root = SceneNode()
    application.getController().getScene().getRoot.return_value = root
    application.getOperationStack().changed.connect.assert_any_call(print_information._onOperationStackChanged)
    operation_stack = OperationStack(MagicMock())
    operation_stack.changed = Signal(type = Signal.Direct)  # Other types are only delivered with a running application.
    operation_stack.changed.connect(print_information._onOperationStackChanged)
    group = SceneNode(parent = root)
    model, grouped_model = SceneNode(), SceneNode()
    model.addDecorator(SliceableObjectDecorator())
    grouped_model.addDecorator(SliceableObjectDecorator())

    # The comparison stays as long as there is a model on the build plate.
    operation_stack.push(AddSceneNodeOperation(model, root))
    isForgotten()
    operation_stack.push(AddSceneNodeOperation(grouped_model, group))
    assert not isForgotten()
    operation_stack.push(RemoveSceneNodeOperation(model))
    assert not isForgotten()

    # An empty build plate is noticed even if the next model follows right away.
    operation_stack.push(RemoveSceneNodeOperation(grouped_model))
    operation_stack.push(AddSceneNodeOperation(model, root))
    assert isForgotten()
    operation_stack.undo()
    operation_stack.undo()
    assert group.getChildren() == [grouped_model]
    assert isForgotten()

    # The signal for a changed printer is also emitted for the same printer.
    application.globalContainerStackChanged.connect.assert_any_call(print_information._onGlobalContainerStackChanged)
    print_information._onGlobalContainerStackChanged()
    assert not isForgotten()
    application.getGlobalContainerStack.return_value = MagicMock()
    application.getGlobalContainerStack().getProperty.return_value = None
    print_information._onGlobalContainerStackChanged()
    assert isForgotten()


def test_sliceComparisonDisabledWithAutoSlice():
    preferences = {"cura/currency": "€", "general/auto_slice": False}
    print_information = getPrintInformationWithPreferences(preferences)
    print_information._application.getPreferences().preferenceChanged.connect.assert_any_call(print_information._onPreferenceChanged)

    sliceWith(print_information, 600, 5.0, 1.0)
    sliceWith(print_information, 900, 6.0, 1.2)
    assert print_information.sliceComparison != {}

    preferences["general/auto_slice"] = True
    print_information._onPreferenceChanged("general/auto_slice")
    assert print_information.sliceComparison == {}
    sliceWith(print_information, 1200, 7.0, 1.4)
    sliceWith(print_information, 1500, 8.0, 1.6)
    assert print_information.sliceComparison == {}

    # Automatic slices are not used once manual slicing resumes.
    preferences["general/auto_slice"] = False
    print_information._onPreferenceChanged("general/auto_slice")
    sliceWith(print_information, 1800, 9.0, 1.8)
    assert print_information.sliceComparison == {}
    sliceWith(print_information, 2400, 10.0, 2.0)
    assert print_information.sliceComparison["time"] == {"previous": "00:30", "change": "+00:10", "direction": 1}
