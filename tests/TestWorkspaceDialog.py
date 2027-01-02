# Copyright (c) 2027 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from importlib import import_module
from unittest.mock import MagicMock, patch

import pytest

from UM.Settings.ContainerStack import ContainerStack
from UM.Settings.DefinitionContainer import DefinitionContainer
from UM.Settings.SettingDefinition import SettingDefinition

WorkspaceDialog = import_module("plugins.3MFReader.WorkspaceDialog")


@pytest.fixture
def dialog():
    with patch.multiple(WorkspaceDialog, CuraApplication = MagicMock(), ContainerRegistry = MagicMock(),
                        PluginRegistry = MagicMock(), MachineListModel = MagicMock(), SpecificSettingsModel = MagicMock()):
        WorkspaceDialog.PluginRegistry.getInstance().getPluginPath.return_value = None  # Don't load the QML.
        yield WorkspaceDialog.WorkspaceDialog(MagicMock())


# Printer definitions specify the number of extruders either as default value or as value, which is read as a formula.
@pytest.mark.parametrize("definition_override", [{"default_value": 2}, {"default_value": 1, "value": 2}])
@pytest.mark.parametrize("project_count, printer_count, can_keep", [
    (None, None, True),  # Neither the project nor the printer changed the number of extruders.
    (None, 1, False),
    (1, None, False),
    (1, 1, True),
])
def test_canKeepMachineSettings(dialog, definition_override, project_count, printer_count, can_keep):
    definition = DefinitionContainer("printer_definition")
    setting = SettingDefinition("machine_extruder_count", definition)
    setting.deserialize({"type": "int", "label": "", "description": "", **definition_override})
    definition.addDefinition(setting)
    printer = ContainerStack("printer")
    printer.definition = definition
    printer.addContainer(definition)
    if printer_count is not None:
        printer.addContainer(MagicMock(getProperty = MagicMock(return_value = printer_count)))

    dialog._updatable_machines_model.items = [{"id": "printer"}]
    dialog.setUpdatableMachines([printer], project_count)
    dialog.setMachineToOverride("printer")
    dialog.setResolveStrategy("machine", "override")

    assert dialog.canKeepMachineSettings == can_keep
