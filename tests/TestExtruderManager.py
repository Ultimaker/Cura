
from unittest.mock import MagicMock, patch


def createMockedExtruder(extruder_id):
    extruder = MagicMock()
    extruder.getId = MagicMock(return_value = extruder_id)
    return extruder


def test_getAllExtruderSettings(extruder_manager):
    extruder_1 = createMockedExtruder("extruder_1")
    extruder_1.getProperty = MagicMock(return_value ="beep")
    extruder_2 = createMockedExtruder("extruder_2")
    extruder_2.getProperty = MagicMock(return_value="zomg")
    extruder_manager.getActiveExtruderStacks = MagicMock(return_value = [extruder_1, extruder_2])
    assert extruder_manager.getAllExtruderSettings("whatever", "value") == ["beep", "zomg"]


def test_getUsedExtruderStacks_missingAssignment(extruder_manager, application, global_stack, container_registry):
    application.getGlobalContainerStack.return_value = global_stack
    application.getController().getScene().getRoot().isSelectable.return_value = False
    application.getMachineManager().defaultExtruderPosition = "1"
    extruders = {name: MagicMock(id = name) for name in ("left", "right")}
    global_stack.extruderList = list(extruders.values())
    for position, extruder in enumerate(global_stack.extruderList):
        extruder.getMetaDataEntry.return_value = str(position)

    assignments = {"flooring_extruder_nr": None, "infill_extruder_nr": 0}
    global_stack.getProperty.side_effect = lambda key, prop: assignments.get(key, "-1" if key.endswith("_nr") else None)
    container_registry.findContainerStacks.side_effect = lambda id: [extruders[id]]

    with patch("UM.Settings.ContainerRegistry.ContainerRegistry.getInstance", return_value = container_registry):
        assert extruder_manager.getUsedExtruderStacks() == [extruders["left"]]
