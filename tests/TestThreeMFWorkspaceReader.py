# Copyright (c) 2027 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from importlib import import_module
from unittest.mock import MagicMock, patch
import zipfile

from UM.Settings.ContainerRegistry import ContainerRegistry
from cura.Settings.GlobalStack import GlobalStack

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


def test_preRead_upgradedPrinterType_offersPrintersOfUpgradedType(tmp_path, application, container_registry):
    # The project was made with a printer type that the version upgrade replaces, such as an UM2 with an Olsson Block.
    definitions = {definition_id: MagicMock(**{"getName.return_value": name}) for definition_id, name in
                   {"old_type": "Old Type", "new_type": "New Type"}.items()}
    printers = {definition_id: MagicMock(definition = definition) for definition_id, definition in definitions.items()}
    container_registry.findDefinitionContainers = lambda id: [definitions[id]]
    container_registry.findDefinitionContainersMetadata = lambda id: [{"type": "machine", "name": definitions[id].getName()}]
    container_registry.findContainerStacks = lambda name = None, **_: [] if name else list(printers.values())
    container_registry.getInstance.return_value = container_registry
    container_registry.getMimeTypeForContainer = ContainerRegistry.getMimeTypeForContainer

    stack = "[general]\nname = Printer\n[metadata]\ntype = machine\n[containers]\n" \
            + "".join(f"{index} = empty\n" for index in range(7)) + "7 = old_type\n"
    project = str(tmp_path / "project.3mf")
    with zipfile.ZipFile(project, "w") as archive:
        archive.writestr("Cura/old_type.def.json", "{}")
        archive.writestr("Cura/printer.global.cfg", stack)
        archive.writestr("Cura/preferences.cfg", "[general]\nversion = 7\n")

    dialog = MagicMock(**{"getResult.return_value": {}})  # Cancels opening the project.
    dialog.updatableMachinesModel.count = 0
    mesh_reader = application.getMeshFileHandler.return_value.getReaderForFile.return_value
    mesh_reader.preRead.return_value = ThreeMFWorkspaceReader.WorkspaceReader.PreReadResult.accepted
    with patch.multiple(ThreeMFWorkspaceReader, Application = application, CuraApplication = application,
                        ContainerRegistry = container_registry), \
            patch.object(GlobalStack, "_updateSerialized", lambda serialized, _: serialized.replace("old_type", "new_type")):
        reader = ThreeMFWorkspaceReader.ThreeMFWorkspaceReader()
        reader._getXmlProfileClass = lambda: None
        reader._material_container_suffix = "xml.fdm_material"
        reader.makePreReadDialog = lambda dialog_closed_event: dialog_closed_event.set() or dialog
        reader.preRead(project)

    dialog.setUpdatableMachines.assert_called_once_with([printers["new_type"]], None)
    dialog.setMachineType.assert_called_once_with("New Type")
