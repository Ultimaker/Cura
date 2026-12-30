from unittest.mock import patch, MagicMock

import pytest

from UM.Settings.SettingFunction import SettingFunction
from UM.Settings.SettingInstance import InstanceState
from cura.Settings.SettingInheritanceManager import SettingInheritanceManager

setting_function = SettingFunction("")
setting_function.getUsedSettingKeys = MagicMock(return_value = ["omg", "zomg"])

setting_property_dict = {"setting_1": {},
                         "setting_2": {"state": InstanceState.User, "enabled": False},
                         "setting_3": {"state": InstanceState.User, "enabled": True},
                         "setting_4": {"state": InstanceState.User, "enabled": True, "value": 12},
                         "setting_5": {"state": InstanceState.User, "enabled": True, "value": setting_function}}


def getPropertySideEffect(*args, **kwargs):
    properties = setting_property_dict.get(args[0])
    if properties:
        return properties.get(args[1])


@pytest.fixture
def setting_inheritance_manager():
    with patch("UM.Application.Application.getInstance"):
        with patch("cura.Settings.ExtruderManager.ExtruderManager.getInstance"):
            return SettingInheritanceManager()

@pytest.fixture
def mocked_stack():
    mocked_stack = MagicMock()
    mocked_stack.getProperty = MagicMock(side_effect=getPropertySideEffect)
    mocked_stack.getNextStack = MagicMock(return_value = None)
    mocked_stack.getAllKeys = MagicMock(return_value = ["omg", "zomg", "blarg"])
    return mocked_stack

def test_getChildrenKeysWithOverrideNoGlobalStack(setting_inheritance_manager):
    setting_inheritance_manager._global_container_stack = None
    assert setting_inheritance_manager.getChildrenKeysWithOverride("derp") == []


def test_getChildrenKeysWithOverrideEmptyDefinitions(setting_inheritance_manager):
    mocked_global_container = MagicMock()
    mocked_global_container.definition.findDefinitions = MagicMock(return_value = [])
    setting_inheritance_manager._global_container_stack = mocked_global_container
    assert setting_inheritance_manager.getChildrenKeysWithOverride("derp") == []


def test_getChildrenKeysWithOverride(setting_inheritance_manager):
    mocked_global_container = MagicMock()
    mocked_definition = MagicMock()
    mocked_definition.getAllKeys = MagicMock(return_value = ["omg", "zomg", "blarg"])
    mocked_global_container.definition.findDefinitions = MagicMock(return_value=[mocked_definition])
    setting_inheritance_manager._global_container_stack = mocked_global_container

    setting_inheritance_manager._settings_with_inheritance_warning = ["omg", "zomg"]

    assert setting_inheritance_manager.getChildrenKeysWithOverride("derp") == ["omg", "zomg"]


def test_manualRemoveOverrideWrongSetting(setting_inheritance_manager):
    setting_inheritance_manager._settings_with_inheritance_warning = ["omg", "zomg"]
    assert setting_inheritance_manager.settingsWithInheritanceWarning == ["omg", "zomg"]

    # Shouldn't do anything
    setting_inheritance_manager.manualRemoveOverride("BLARG")
    assert setting_inheritance_manager.settingsWithInheritanceWarning == ["omg", "zomg"]


def test_manualRemoveOverrideExistingSetting(setting_inheritance_manager):
    setting_inheritance_manager._settings_with_inheritance_warning = ["omg", "zomg"]
    assert setting_inheritance_manager.settingsWithInheritanceWarning == ["omg", "zomg"]

    # Shouldn't do anything
    setting_inheritance_manager.manualRemoveOverride("omg")
    assert setting_inheritance_manager.settingsWithInheritanceWarning == ["zomg"]


def test_getOverridesForExtruderNoGlobalStack(setting_inheritance_manager):
    setting_inheritance_manager._global_container_stack = None
    assert setting_inheritance_manager.getOverridesForExtruder("derp", 0) == []


def test_settingIsOverwritingInheritanceNoUserState(setting_inheritance_manager, mocked_stack):
    # Setting 1 doesn't have a user state, so it can't have an override
    assert not setting_inheritance_manager._settingIsOverwritingInheritance("setting_1", mocked_stack)


def test_settingIsOverwritingInheritanceNotEnabled(setting_inheritance_manager, mocked_stack):
    # Setting 2 doesn't have a enabled, so it can't have an override
    assert not setting_inheritance_manager._settingIsOverwritingInheritance("setting_2", mocked_stack)


def test_settingIsOverwritingInheritanceNoContainers(setting_inheritance_manager, mocked_stack):
    mocked_stack.getContainers = MagicMock(return_value = [])
    # All the properties are correct, but there are no containers :(
    assert not setting_inheritance_manager._settingIsOverwritingInheritance("setting_3", mocked_stack)


def test_settingIsOverwritingInheritanceNoneValue(setting_inheritance_manager, mocked_stack):
    mocked_container = MagicMock()
    mocked_container.getProperty = MagicMock(side_effect=getPropertySideEffect)
    mocked_stack.getContainers = MagicMock(return_value = [mocked_container])

    # Setting 3 doesn't have a value, so even though the container is there, it's value is None
    assert not setting_inheritance_manager._settingIsOverwritingInheritance("setting_3", mocked_stack)


def test_settingIsOverwritingInheritanceNoSettingFunction(setting_inheritance_manager, mocked_stack):
    mocked_container = MagicMock()
    mocked_container.getProperty = MagicMock(side_effect=getPropertySideEffect)
    mocked_stack.getContainers = MagicMock(return_value=[mocked_container])

    # Setting 4 does have a value, but it's not a settingFunction
    assert not setting_inheritance_manager._settingIsOverwritingInheritance("setting_4", mocked_stack)


def test_settingIsOverwritingInheritanceSingleSettingFunction(setting_inheritance_manager, mocked_stack):
    mocked_container = MagicMock()
    mocked_container.getProperty = MagicMock(side_effect=getPropertySideEffect)
    mocked_stack.getContainers = MagicMock(return_value=[mocked_container])
    setting_inheritance_manager._active_container_stack = mocked_stack
    # Setting 5 does have a value, but we only have one container filled
    assert not setting_inheritance_manager._settingIsOverwritingInheritance("setting_5", mocked_stack)


def test_settingIsOverwritingInheritance(setting_inheritance_manager, mocked_stack):
    mocked_container = MagicMock()
    mocked_second_container = MagicMock()
    mocked_second_container.getProperty = MagicMock(return_value = 12)
    mocked_container.getProperty = MagicMock(side_effect=getPropertySideEffect)
    mocked_stack.getContainers = MagicMock(return_value=[mocked_second_container, mocked_container])
    setting_inheritance_manager._active_container_stack = mocked_stack

    assert setting_inheritance_manager._settingIsOverwritingInheritance("setting_5", mocked_stack)


@pytest.mark.parametrize("child_indexed", [True, False], ids = ["indexed", "unindexed"])
def test_updateReusesFlattenedContainersAndMarksCategory(setting_inheritance_manager, child_indexed):
    fn = SettingFunction("")
    fn.getUsedSettingKeys = MagicMock(return_value = ["omg"])

    user_container = MagicMock()
    user_container.getProperty = MagicMock(side_effect = lambda key, prop: 12 if prop == "value" else None)
    def_container = MagicMock()
    def_container.getProperty = MagicMock(side_effect = lambda key, prop: fn if prop == "value" else None)

    active_stack = MagicMock()
    active_stack.getTop = MagicMock(return_value = user_container)
    active_stack.getContainers = MagicMock(return_value = [user_container, def_container])
    active_stack.getNextStack = MagicMock(return_value = None)
    active_stack.getAllKeys = MagicMock(return_value = {"omg", "k1", "k2", "k3"})
    active_stack.getAllKeysWithUserState = MagicMock(return_value = ["k1", "k2", "k3"])
    active_stack.getProperty = MagicMock(side_effect = lambda key, prop: True if prop == "enabled" else None)

    category = MagicMock()
    category.key = "cat_speed"
    category.type = "category"
    category.parent = None
    child = MagicMock()
    child.key = "k2"
    child.type = "float"
    child.parent = category
    child.children = []
    category.children = [child]
    category.getAllKeys.return_value = {"cat_speed", "k2"}

    def find_def_side_effect(key = None, type = None):
        if key == "k2" and child_indexed:
            return [child]
        if key == "cat_speed" or type == "category":
            return [category]
        return []

    global_stack = MagicMock()
    global_stack.definition.findDefinitions = MagicMock(side_effect = find_def_side_effect)

    setting_inheritance_manager._global_container_stack = global_stack
    setting_inheritance_manager._active_container_stack = active_stack

    setting_inheritance_manager._update()

    assert setting_inheritance_manager.settingsWithInheritanceWarning == ["k1", "k2", "k3", "cat_speed"]
    assert "k2" in setting_inheritance_manager.getChildrenKeysWithOverride("cat_speed")
    assert active_stack.getContainers.call_count == 1
    assert active_stack.getAllKeys.call_count == 1


def test_getOverridesForExtruderAndHasOverrides(setting_inheritance_manager):
    fn = SettingFunction("")
    fn.getUsedSettingKeys = MagicMock(return_value = ["omg"])

    user_container = MagicMock()
    user_container.getProperty = MagicMock(side_effect = lambda key, prop: 12 if prop == "value" else None)
    def_container = MagicMock()
    def_container.getProperty = MagicMock(side_effect = lambda key, prop: fn if prop == "value" else None)

    extruder_stack = MagicMock()
    extruder_stack.getTop = MagicMock(return_value = user_container)
    extruder_stack.getContainers = MagicMock(return_value = [user_container, def_container])
    extruder_stack.getNextStack = MagicMock(return_value = None)
    extruder_stack.getAllKeys = MagicMock(return_value = {"omg", "parent_key", "child_a", "child_b"})
    extruder_stack.getProperty = MagicMock(
        side_effect = lambda key, prop: InstanceState.User if prop == "state" else (True if prop == "enabled" else None)
    )

    mocked_definition = MagicMock()
    mocked_definition.getAllKeys = MagicMock(return_value = ["parent_key", "child_a", "child_b"])
    global_stack = MagicMock()
    global_stack.definition.findDefinitions = MagicMock(return_value = [mocked_definition])

    setting_inheritance_manager._global_container_stack = global_stack
    setting_inheritance_manager._active_container_stack = extruder_stack

    ext_mgr = MagicMock()
    ext_mgr.getExtruderStack = MagicMock(return_value = extruder_stack)
    with patch("cura.Settings.SettingInheritanceManager.ExtruderManager.getInstance", return_value = ext_mgr):
        overrides = setting_inheritance_manager.getOverridesForExtruder("parent_key", "0")
        assert overrides == ["parent_key", "child_a", "child_b"]
        assert extruder_stack.getContainers.call_count == 1
        assert extruder_stack.getAllKeys.call_count == 1

        mocked_definition.getAllKeys.reset_mock()
        assert setting_inheritance_manager.hasOverrides("parent_key", "0") is True
        mocked_definition.getAllKeys.assert_not_called()


def test_enumOnlySettingFunctionTreatedAsFixedValue(setting_inheritance_manager, mocked_stack):
    enum_fn = SettingFunction("")
    enum_fn.getUsedSettingKeys = MagicMock(return_value = ["not_a_real_setting"])
    real_fn = SettingFunction("")
    real_fn.getUsedSettingKeys = MagicMock(return_value = ["omg"])

    c_top = MagicMock()
    c_top.getProperty = MagicMock(return_value = 5)
    c_enum = MagicMock()
    c_enum.getProperty = MagicMock(return_value = enum_fn)
    c_real = MagicMock()
    c_real.getProperty = MagicMock(return_value = real_fn)

    mocked_stack.getTop = MagicMock(return_value = c_top)
    mocked_stack.getContainers = MagicMock(return_value = [c_enum, c_real])
    setting_inheritance_manager._active_container_stack = mocked_stack

    assert setting_inheritance_manager._settingIsOverwritingInheritance("setting_4", mocked_stack) is True
