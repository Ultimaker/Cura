# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import os
from unittest.mock import MagicMock, patch

import pytest

from UM.Settings.DefinitionContainer import DefinitionContainer
from UM.Settings.InstanceContainer import InstanceContainer
from UM.Settings.PropertyEvaluationContext import PropertyEvaluationContext
from UM.Settings.SettingFunction import SettingFunction
from UM.Settings.SettingInstance import SettingInstance

from cura.CuraApplication import CuraApplication
from cura.Settings.CuraContainerStack import _ContainerIndexes
from cura.Settings.ExtruderStack import ExtruderStack
from cura.Settings.GlobalStack import GlobalStack
from cura.Settings.PerObjectContainerStack import PerObjectContainerStack


@pytest.fixture(scope = "module")
def fdmprinter() -> DefinitionContainer:
    CuraApplication._initializeSettingDefinitions()

    path = os.path.join(os.path.dirname(__file__), "..", "..", "resources", "definitions", "fdmprinter.def.json")
    definition = DefinitionContainer("fdmprinter")
    upgrade_manager = MagicMock()
    upgrade_manager.updateFilesData.return_value = None  # Nothing to upgrade.
    with patch("UM.VersionUpgradeManager.VersionUpgradeManager.getInstance", MagicMock(return_value = upgrade_manager)):
        with open(path, encoding = "utf-8") as data:
            definition.deserialize(data.read())
    return definition


@pytest.fixture()
def per_object_stack(application, fdmprinter):
    """The settings of an object on a printer with one extruder, using the formulas of fdmprinter."""

    global_stack = GlobalStack("global")
    extruder_stack = ExtruderStack("extruder")
    for stack in (global_stack, extruder_stack):
        stack._containers[_ContainerIndexes.Definition] = fdmprinter
    extruder_stack.setMetaDataEntry("position", "0")
    extruder_stack.setNextStack(global_stack)
    global_stack._extruders = {"0": extruder_stack}

    object_stack = PerObjectContainerStack("object")
    object_stack._containers[_ContainerIndexes.UserChanges] = InstanceContainer("object_user")

    application.getGlobalContainerStack.return_value = global_stack
    application.getMachineManager().activeMachine = global_stack
    application.getMachineManager().defaultExtruderPosition = "0"

    with patch("UM.Application.Application.getInstance", MagicMock(return_value = application)):
        with patch.dict(SettingFunction._SettingFunction__eval_globals):  # Don't change it for other tests.
            CuraApplication._initializeSettingFunctions(application)
            application.getCuraFormulaFunctions.return_value = application._cura_formula_functions
            object_stack.setNextStack(extruder_stack)
            yield object_stack


def setOnObject(stack: PerObjectContainerStack, key: str, value) -> None:
    """Pick a setting for the object and change it, like the Per Model Settings do."""

    container = stack.getContainer(0)
    instance = SettingInstance(stack.getSettingDefinition(key), container)
    instance.resetState()
    container.addInstance(instance)
    container.setProperty(key, "value", value)


@pytest.mark.parametrize("key, value, dependent_keys", [
    ("support_z_distance", 1.0, ["support_top_distance"]),
    ("support_interface_enable", True, ["support_roof_enable", "support_bottom_enable"]),
    ("support_interface_height", 3.0, ["support_roof_height", "support_bottom_height"]),
    ("minimum_interface_area", 20.0, ["minimum_roof_area", "minimum_bottom_area"])
])
def test_dependentSettingsUseValueOfObject(per_object_stack, key, value, dependent_keys):
    extruder_stack = per_object_stack.getNextStack()
    before = {dependent: extruder_stack.getProperty(dependent, "value") for dependent in dependent_keys}
    assert value not in before.values()

    setOnObject(per_object_stack, key, value)

    for dependent in dependent_keys:
        assert per_object_stack.getProperty(dependent, "value") == value
        # The Per Model Settings panel brings its own context.
        assert per_object_stack.getProperty(dependent, "value", PropertyEvaluationContext(per_object_stack)) == value
        assert extruder_stack.getProperty(dependent, "value") == before[dependent]


def test_dependentSettingOfObjectKeepsOwnValue(per_object_stack):
    setOnObject(per_object_stack, "support_z_distance", 1.0)
    setOnObject(per_object_stack, "support_top_distance", 0.4)

    assert per_object_stack.getProperty("support_top_distance", "value") == 0.4


def test_dependentSettingUsesExtruderWithoutValueOfObject(per_object_stack):
    extruder_stack = per_object_stack.getNextStack()

    for key in ("support_top_distance", "support_roof_enable", "support_roof_height", "minimum_roof_area"):
        assert per_object_stack.getProperty(key, "value") == extruder_stack.getProperty(key, "value")
