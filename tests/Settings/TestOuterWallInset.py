# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from pathlib import Path
from typing import Any, Callable
from unittest.mock import MagicMock
import pytest

from UM.Settings.ContainerStack import ContainerStack
from UM.Settings.DefinitionContainer import DefinitionContainer
from UM.Settings.InstanceContainer import InstanceContainer
from UM.Settings.Validator import ValidatorState
from UM.VersionUpgradeManager import FilesDataUpdateResult
from cura.CuraApplication import CuraApplication
from cura.Settings.CuraContainerRegistry import CuraContainerRegistry

RESOURCES = Path(__file__).parents[2] / "resources"


@pytest.fixture()
def validate_inset(
    application: CuraApplication,
    container_registry: CuraContainerRegistry,
    monkeypatch: pytest.MonkeyPatch
) -> Callable[..., ValidatorState]:
    """Gives a function to validate the outer wall inset of a profile with the given setting values."""

    upgrade_manager = MagicMock()
    upgrade_manager.updateFilesData = FilesDataUpdateResult  # The definition is up to date, so pass it on unchanged.
    monkeypatch.setattr("UM.VersionUpgradeManager.VersionUpgradeManager.getInstance", lambda: upgrade_manager)
    monkeypatch.setattr("UM.Application.Application.getInstance", lambda: application)
    monkeypatch.setattr("UM.Settings.InstanceContainer._containerRegistry", container_registry)

    CuraApplication._initializeSettingDefinitions()
    definition = DefinitionContainer("fdmprinter")
    definition.deserialize((RESOURCES / "definitions" / "fdmprinter.def.json").read_text(encoding = "utf-8"))
    container_registry.addContainer(definition)

    def validate(**values: Any) -> ValidatorState:
        # Use a new stack every time, since stacks cache their property values.
        profile = InstanceContainer("profile")
        profile.setDefinition(definition.getId())
        for key, value in values.items():
            profile.setProperty(key, "value", value)
        stack = ContainerStack("stack")
        stack.addContainer(definition)
        stack.addContainer(profile)
        return stack.getProperty("wall_0_inset", "validationState")

    return validate


@pytest.mark.parametrize("spiralize, inset, expected_state", [
    (False, -10, ValidatorState.MinimumError),
    (False, -0.05, ValidatorState.MinimumError),
    (False, 0, ValidatorState.Valid),
    (False, 0.05, ValidatorState.Valid),
    (True, -0.05, ValidatorState.MinimumWarning),
    (True, 0, ValidatorState.Valid)
])
def test_negativeInsetOnlyWhenSpiralizing(
    validate_inset: Callable[..., ValidatorState],
    spiralize: bool,
    inset: float,
    expected_state: ValidatorState
) -> None:
    """The engine ignores a negative inset for regular walls, so it must prevent slicing. Spiralized walls use it."""

    assert validate_inset(magic_spiralize = spiralize, wall_0_inset = inset) == expected_state


def test_bundledProfilesCanSlice(validate_inset: Callable[..., ValidatorState]) -> None:
    """None of the profiles that we ship may prevent slicing because of their outer wall inset."""

    faulty_profiles = []
    for folder in ("quality", "variants", "intent"):
        for path in (RESOURCES / folder).rglob("*.inst.cfg"):
            profile = InstanceContainer._readAndValidateSerialized(path.read_text(encoding = "utf-8"))
            if "values" not in profile or "wall_0_inset" not in profile["values"]:
                continue
            state = validate_inset(wall_0_inset = profile["values"]["wall_0_inset"])
            if state not in (ValidatorState.Valid, ValidatorState.MinimumWarning, ValidatorState.MaximumWarning):
                faulty_profiles.append(path.name)
    assert not faulty_profiles
