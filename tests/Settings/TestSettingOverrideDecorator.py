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
    assert application.getBackend().needsSlicing.call_count == 2


def test_onSettingEnableChanged(setting_override_decorator):
    # On creation the needs slicing should be called once (as it being added should trigger a reslice)
    assert application.getBackend().needsSlicing.call_count == 1
    with patch("UM.Application.Application.getInstance", MagicMock(return_value=application)):
        setting_override_decorator._onSettingChanged("blarg", "enabled")

    # Once we set a property that is not a value, no re-slice should happen.
    assert application.getBackend().needsSlicing.call_count == 1


def test_setActiveExtruder(setting_override_decorator):
    setting_override_decorator.activeExtruderChanged.emit = MagicMock()
    with patch("cura.Settings.ExtruderManager.ExtruderManager.getInstance", MagicMock(return_value=extruder_manager)):
        with patch("UM.Settings.ContainerRegistry.ContainerRegistry.getInstance", MagicMock(return_value=container_registry)):
            setting_override_decorator.setActiveExtruder("ZOMG")
    setting_override_decorator.activeExtruderChanged.emit.assert_called_once_with()
    assert setting_override_decorator.getActiveExtruder() == "ZOMG"


def test_deepcopy_preserves_flags_and_avoids_redundant_registry_and_slice_calls():
    import copy

    ext_stack = MagicMock(name="extruder_stack")
    ext_stack.getId.return_value = "extruder_0"
    ext_stack.getMetaDataEntry.side_effect = lambda k, default=None: "0" if k == "position" else default
    ext_stack.getNextStack.return_value = None

    reg = MagicMock(name="registry")
    reg.findContainerStacks.return_value = [ext_stack]
    reg.findContainersMetadata.return_value = [{"id": "extruder_0", "position": "0"}]

    em = MagicMock(name="extruder_manager")
    em.getExtruderStack.return_value = ext_stack

    app = MagicMock(name="app")
    app.getContainerRegistry.return_value = reg

    with patch("UM.Settings.ContainerRegistry.ContainerRegistry.getInstance", return_value=reg), \
         patch("UM.Application.Application.getInstance", return_value=app), \
         patch("cura.Settings.ExtruderManager.ExtruderManager.getInstance", return_value=em):
        dec = SettingOverrideDecorator()
        dec._is_cutting_mesh = True
        dec._is_non_printing_mesh = True

        reg.findContainerStacks.reset_mock()
        em.resetSelectedObjectExtruders.reset_mock()
        app.getBackend().needsSlicing.reset_mock()

        copied = copy.deepcopy(dec)

        assert copied.getActiveExtruder() == "extruder_0"
        assert copied.getStack().getNextStack() is ext_stack
        assert copied.getStack().getContainer(0).getId() != dec.getStack().getContainer(0).getId()
        assert copied.isCuttingMesh() is True
        assert copied.isNonPrintingMesh() is True
        assert reg.findContainerStacks.call_count == 0
        assert em.resetSelectedObjectExtruders.call_count == 0
        assert app.getBackend().needsSlicing.call_count == 0

        # Position lookup should use the attached next_stack without calling findContainers()
        assert copied.getActiveExtruderPosition() == "0"
        assert reg.findContainers.call_count == 0

        # Lazy _cached_values on the user container must also be preserved on deepcopy
        from UM.Settings.SettingDefinition import SettingDefinition
        infill_def = SettingDefinition("infill_sparse_density", None)
        infill_def.deserialize({"label": "Infill", "description": "Infill density", "type": "float", "default_value": 20.0})
        mock_def = MagicMock()
        mock_def.findDefinitions.return_value = [infill_def]
        reg.findDefinitionContainers.return_value = [mock_def]
        dec.getStack().getContainer(0).setCachedValues({"infill_sparse_density": 50})
        with patch("UM.Settings.InstanceContainer._containerRegistry", reg):
            copied_with_cached = copy.deepcopy(dec)
        assert copied_with_cached.getStack().getContainer(0).getProperty("infill_sparse_density", "value") == 50.0
