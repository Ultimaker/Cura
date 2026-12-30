# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from pathlib import Path
from typing import Any, Callable, Dict, List
from unittest.mock import MagicMock
import pytest

from UM.Settings.DefinitionContainer import DefinitionContainer
from UM.Settings.InstanceContainer import InstanceContainer
from UM.Settings.SettingFunction import SettingFunction
from UM.VersionUpgradeManager import FilesDataUpdateResult
from cura.CuraApplication import CuraApplication
from cura.Settings.CuraContainerRegistry import CuraContainerRegistry
from cura.Settings.ExtruderManager import ExtruderManager
from cura.Settings.ExtruderStack import ExtruderStack
from cura.Settings.GlobalStack import GlobalStack

DEFINITION = Path(__file__).parents[2] / "resources" / "definitions" / "fdmprinter.def.json"


@pytest.fixture()
def create_printer(
    application: CuraApplication,
    extruder_manager: ExtruderManager,
    container_registry: CuraContainerRegistry,
    monkeypatch: pytest.MonkeyPatch
) -> Callable[..., GlobalStack]:
    """Gives a function to create a printer, with an extruder for every material that is given."""

    upgrade_manager = MagicMock()
    upgrade_manager.updateFilesData = FilesDataUpdateResult  # The definition is up to date, so pass it on unchanged.
    monkeypatch.setattr("UM.VersionUpgradeManager.VersionUpgradeManager.getInstance", lambda: upgrade_manager)
    monkeypatch.setattr("UM.Application.Application.getInstance", lambda: application)
    monkeypatch.setattr("UM.Settings.InstanceContainer._containerRegistry", container_registry)

    CuraApplication._initializeSettingDefinitions()
    CuraApplication._initializeSettingFunctions(application)
    application.getCuraFormulaFunctions = lambda: application._cura_formula_functions
    application.getExtruderManager = lambda: extruder_manager

    definition = DefinitionContainer("fdmprinter")
    definition.deserialize(DEFINITION.read_text(encoding = "utf-8"))
    container_registry.addContainer(definition)

    def create_container(container_type: str, values: Dict[str, Any]) -> InstanceContainer:
        container = InstanceContainer(container_type)
        container.setMetaDataEntry("type", container_type)
        container.setDefinition(definition.getId())
        for key, value in values.items():
            container.setProperty(key, "value", value)
        return container

    def create(materials: List[Dict[str, Any]], **user_changes: Any) -> GlobalStack:
        printer = GlobalStack("printer")
        printer.definition = definition
        printer.userChanges = create_container("user", {"machine_extruder_count": len(materials), **user_changes})
        extruders = []
        for position, material in enumerate(materials):
            extruder = ExtruderStack(f"extruder_{position}")
            extruder.setMetaDataEntry("position", str(position))
            extruder.material = create_container("material", material)
            extruder.setNextStack(printer)
            extruders.append(extruder)
        application.getMachineManager().activeMachine = printer
        extruder_manager.getActiveExtruderStacks = lambda: extruders
        return printer

    return create


PLA = {"default_material_bed_temperature": 60, "build_volume_temperature": 28}
PETG = {"default_material_bed_temperature": 85, "build_volume_temperature": 35}


@pytest.mark.parametrize("key, expected_values, resolved_value", [
    ("material_bed_temperature", [60, 85], 85),
    ("material_bed_temperature_layer_0", [60, 85], 85),
    ("build_volume_temperature", [28, 35], 28)
])
def test_showsValueOfEachExtruder(
    create_printer: Callable[..., GlobalStack],
    extruder_manager: ExtruderManager,
    key: str,
    expected_values: List[float],
    resolved_value: float
) -> None:
    """The user must be able to see which conflicting values the shared value is resolved from."""

    printer = create_printer([PLA, PETG])

    assert extruder_manager.getInstanceExtruderValues(key) == expected_values
    assert printer.getProperty(key, "value") == resolved_value


def test_userValueIsShared(create_printer: Callable[..., GlobalStack], extruder_manager: ExtruderManager) -> None:
    """A value that the user entered overrides the profiles, so all extruders use it for the settings that follow it."""

    profiles = [{"material_bed_temperature": 65}, {"material_bed_temperature": 90}]
    printer = create_printer(profiles, material_bed_temperature = 70)

    assert extruder_manager.getInstanceExtruderValues("material_bed_temperature_layer_0") == [70, 70]
    assert printer.getProperty("material_bed_temperature_layer_0", "value") == 70


def test_disabledExtruderIsNotShown(
    create_printer: Callable[..., GlobalStack],
    extruder_manager: ExtruderManager
) -> None:
    """Extruders that are turned off don't take part in resolving the value."""

    printer = create_printer([PLA, PETG])
    printer.extruderList[1].setEnabled(False)

    assert extruder_manager.getInstanceExtruderValues("material_bed_temperature") == [60]


def test_formulaCanUseItsOwnSetting(
    create_printer: Callable[..., GlobalStack],
    extruder_manager: ExtruderManager
) -> None:
    """A profile can adjust the value of the same setting from a container below it."""

    formula = "extruderValueFromContainer(0, 'material_bed_temperature', 5) + 5"
    create_printer([{**PLA, "material_bed_temperature": SettingFunction(formula)}])

    assert extruder_manager.getInstanceExtruderValues("material_bed_temperature") == [65]
