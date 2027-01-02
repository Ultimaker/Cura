# Copyright (c) 2027 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from importlib import import_module
from unittest.mock import MagicMock, patch

ThreeMFWorkspaceReader = import_module("plugins.3MFReader.ThreeMFWorkspaceReader")


def test_keepMachineSettingsOfActiveMachine_updatesNumberExtrudersEnabled(application, machine_manager, global_stack, container_registry):
    # Both extruders of the active machine were enabled. The project has disabled the second one.
    definition_changes = {"extruders_enabled_count": 2}
    global_stack.definitionChanges.getProperty = lambda key, _: definition_changes.get(key)
    global_stack.definitionChanges.setProperty = lambda key, _, value: definition_changes.update({key: value})
    global_stack.getProperty = lambda key, _: {"machine_extruder_count": 2}.get(key)
    global_stack.extruderList = [MagicMock(isEnabled = True), MagicMock(isEnabled = False)]

    application.getMachineManager.return_value = machine_manager
    machine_manager._validateVariantsAndMaterials = MagicMock()  # Not testing that function.
    reader = MagicMock(_resolve_strategies = {"definition_changes": "keep"}, _quality_changes_to_apply = "")
    with patch.multiple(ThreeMFWorkspaceReader, Application = application, ContainerTree = MagicMock()), \
            patch("cura.Settings.CuraContainerRegistry.CuraContainerRegistry.getInstance", return_value = container_registry), \
            patch("cura.Settings.ExtruderManager.ExtruderManager.getInstance"):
        ThreeMFWorkspaceReader.ThreeMFWorkspaceReader._updateActiveMachine(reader, global_stack, {}, is_ucp = False)

    assert definition_changes["extruders_enabled_count"] == 1
