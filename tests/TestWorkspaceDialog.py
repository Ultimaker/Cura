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
def printers():
    """The printers that were added to Cura."""
    return []


@pytest.fixture
def dialog(printers):
    registry = MagicMock()
    registry.findContainerStacks = lambda **metadata: [] if "is_abstract_machine" in metadata else list(printers)
    with patch.multiple(WorkspaceDialog, CuraApplication = MagicMock(), ContainerRegistry = MagicMock(),
                        PluginRegistry = MagicMock(), SpecificSettingsModel = MagicMock()), \
            patch("cura.Machines.Models.MachineListModel.CuraContainerRegistry.getInstance", return_value = registry), \
            patch("cura.CuraApplication.CuraApplication.getInstance"):
        WorkspaceDialog.PluginRegistry.getInstance().getPluginPath.return_value = None  # Don't load the QML.
        yield WorkspaceDialog.WorkspaceDialog(MagicMock())


def createPrinter(printer_id, definition_override, extruder_count = None):
    definition = DefinitionContainer("printer_definition")
    setting = SettingDefinition("machine_extruder_count", definition)
    setting.deserialize({"type": "int", "label": "", "description": "", **definition_override})
    definition.addDefinition(setting)
    printer = ContainerStack(printer_id)
    printer.definition = definition
    printer.addContainer(definition)
    if extruder_count is not None:
        printer.addContainer(MagicMock(getProperty = MagicMock(return_value = extruder_count)))
    return printer


# Printer definitions specify the number of extruders either as default value or as value, which is read as a formula.
@pytest.mark.parametrize("definition_override", [{"default_value": 2}, {"default_value": 1, "value": 2}])
@pytest.mark.parametrize("project_count, printer_count, can_keep", [
    (None, None, True),  # Neither the project nor the printer changed the number of extruders.
    (None, 1, False),
    (1, None, False),
    (1, 1, True),
])
def test_canKeepMachineSettings(dialog, printers, definition_override, project_count, printer_count, can_keep):
    printers.append(createPrinter("printer", definition_override, printer_count))

    dialog.setUpdatableMachines(printers, project_count)
    dialog.setMachineToOverride("printer")
    dialog.setResolveStrategy("machine", "override")

    assert dialog.canKeepMachineSettings == can_keep


@pytest.mark.parametrize("has_listed_printer, can_keep", [
    (True, True),  # Opening the project overrides the hidden printer.
    (False, False),  # Opening the project creates a new printer.
])
def test_canKeepMachineSettings_hiddenPrinter(dialog, printers, has_listed_printer, can_keep):
    printers.append(createPrinter("hidden_printer", {"default_value": 1}))
    printers[0].setMetaDataEntry("hidden", True)
    if has_listed_printer:
        printers.append(createPrinter("listed_printer", {"default_value": 1}))

    dialog.setUpdatableMachines(printers, None)
    dialog.setMachineToOverride("hidden_printer")
    dialog.setResolveStrategy("machine", "override")

    assert dialog.updatableMachinesModel.count == int(has_listed_printer)
    assert dialog.canKeepMachineSettings == can_keep
