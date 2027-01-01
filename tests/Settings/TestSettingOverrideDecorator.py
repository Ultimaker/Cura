from typing import Callable
from unittest.mock import patch, MagicMock

import pytest

from cura.Settings.SettingOverrideDecorator import SettingOverrideDecorator


extruder_manager = MagicMock(name= "ExtruderManager")
application = MagicMock(name="application")
container_registry = MagicMock(name="container_registry")

@pytest.fixture()
def setting_override_decorator():
    # Ensure that all the call counts and the like are reset.
    container_registry.reset_mock()
    application.reset_mock()
    extruder_manager.reset_mock()

    # Actually create the decorator.
    with patch("UM.Settings.ContainerRegistry.ContainerRegistry.getInstance", MagicMock(return_value=container_registry)):
        with patch("UM.Application.Application.getInstance", MagicMock(return_value=application)):
            with patch("cura.Settings.ExtruderManager.ExtruderManager.getInstance", MagicMock(return_value=extruder_manager)):
                return SettingOverrideDecorator()


def test_onSettingValueChanged(setting_override_decorator):
    def mock_getRawProperty(key, property_name, *args, **kwargs):
        if property_name == "limit_to_extruder":
            return "-1"
        return MagicMock(name="rawProperty")
    container_registry.findContainerStacks().__getitem__().getRawProperty = mock_getRawProperty
    # On creation the needs slicing should be called once (as it being added should trigger a reslice)
    assert application.getBackend().needsSlicing.call_count == 1
    with patch("UM.Application.Application.getInstance", MagicMock(return_value=application)):
        setting_override_decorator._onSettingChanged("blarg", "value")

    # Once we set a setting value, it should trigger again.
    application.getBackend().onSettingValueChanged.assert_called_once_with()


def test_onSettingEnableChanged(setting_override_decorator):
    # On creation the needs slicing should be called once (as it being added should trigger a reslice)
    assert application.getBackend().needsSlicing.call_count == 1
    with patch("UM.Application.Application.getInstance", MagicMock(return_value=application)):
        setting_override_decorator._onSettingChanged("blarg", "enabled")

    # Once we set a property that is not a value, no re-slice should happen.
    assert application.getBackend().needsSlicing.call_count == 1
    application.getBackend().onSettingValueChanged.assert_not_called()


@pytest.mark.parametrize("key, non_printing, is_modifier", [
    ("support_mesh", False, SettingOverrideDecorator.isSupportMesh),
    ("cutting_mesh", True, SettingOverrideDecorator.isCuttingMesh),
    ("infill_mesh", True, SettingOverrideDecorator.isInfillMesh),
    ("anti_overhang_mesh", True, SettingOverrideDecorator.isAntiOverhangMesh)
])
def test_removeLastOverride(
    setting_override_decorator: SettingOverrideDecorator, key: str, non_printing: bool,
    is_modifier: Callable[[SettingOverrideDecorator], bool]
) -> None:
    decorator = setting_override_decorator
    values = {key: True}
    stack = decorator.getStack()
    with patch("UM.Application.Application.getInstance", return_value = application), \
            patch.object(stack, "getProperty", side_effect = lambda name, prop: values.get(name)) as get_property, \
            patch.object(stack.userChanges, "getProperty", get_property):
        # A copied stack can already have a modifier when the first inherited value arrives.
        decorator._onSettingChanged("infill_sparse_density", "value")
        assert is_modifier(decorator)
        assert decorator.isNonPrintingMesh() == non_printing
        assert decorator.isNonThumbnailVisibleMesh()

        values.clear()
        decorator._onSettingChanged(key, "value")
        assert not is_modifier(decorator)
        assert not decorator.isNonPrintingMesh()
        assert not decorator.isNonThumbnailVisibleMesh()
        assert application.getBackend().onSettingValueChanged.call_count == 2


def test_setActiveExtruder(setting_override_decorator):
    setting_override_decorator.activeExtruderChanged.emit = MagicMock()
    with patch("cura.Settings.ExtruderManager.ExtruderManager.getInstance", MagicMock(return_value=extruder_manager)):
        with patch("UM.Settings.ContainerRegistry.ContainerRegistry.getInstance", MagicMock(return_value=container_registry)):
            setting_override_decorator.setActiveExtruder("ZOMG")
    setting_override_decorator.activeExtruderChanged.emit.assert_called_once_with()
    assert setting_override_decorator.getActiveExtruder() == "ZOMG"
