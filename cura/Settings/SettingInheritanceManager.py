# Copyright (c) 2017 Ultimaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.
from typing import List, Optional, Set, TYPE_CHECKING

from PyQt6.QtCore import QObject, QTimer, pyqtProperty, pyqtSignal
from UM.FlameProfiler import pyqtSlot
from UM.Application import Application
from UM.Logger import Logger


##    The settingInheritance manager is responsible for checking each setting in order to see if one of the "deeper"
#     containers has a setting function and the topmost one with a value has a value. We need to have this check
#     because some profiles tend to have 'hardcoded' values that break our inheritance. A good example of that are the
#     speed settings. If all the children of print_speed have a single value override, changing the speed won't
#     actually do anything, as only the 'leaf' settings are used by the engine.
from UM.Settings.ContainerStack import ContainerStack
from UM.Settings.Interfaces import ContainerInterface
from UM.Settings.SettingFunction import SettingFunction
from UM.Settings.SettingInstance import InstanceState

from cura.Settings.ExtruderManager import ExtruderManager

if TYPE_CHECKING:
    from cura.Settings.ExtruderStack import ExtruderStack
    from UM.Settings.SettingDefinition import SettingDefinition


class SettingInheritanceManager(QObject):
    def __init__(self, parent = None) -> None:
        super().__init__(parent)

        self._global_container_stack = None  # type: Optional[ContainerStack]
        self._settings_with_inheritance_warning = []  # type: List[str]
        self._active_container_stack = None  # type: Optional[ExtruderStack]

        self._update_timer = QTimer()
        self._update_timer.setInterval(500)
        self._update_timer.setSingleShot(True)
        self._update_timer.timeout.connect(self._update)

        Application.getInstance().globalContainerStackChanged.connect(self._onGlobalContainerChanged)
        ExtruderManager.getInstance().activeExtruderChanged.connect(self._onActiveExtruderChanged)
        self._onGlobalContainerChanged()
        self._onActiveExtruderChanged()

    settingsWithIntheritanceChanged = pyqtSignal()

    @pyqtSlot(str, result = "QStringList")
    def getChildrenKeysWithOverride(self, key: str) -> List[str]:
        """Get the keys of all children settings with an override."""

        if self._global_container_stack is None:
            return []
        definitions = self._global_container_stack.definition.findDefinitions(key=key)
        if not definitions:
            Logger.log("w", "Could not find definition for key [%s]", key)
            return []
        if not self._settings_with_inheritance_warning:
            return []
        warning_set = set(self._settings_with_inheritance_warning)
        return [child_key for child_key in definitions[0].getAllKeys() if child_key in warning_set]

    @pyqtSlot(str, str, result = bool)
    def hasOverrides(self, key: str, extruder_index: str) -> bool:
        if self._global_container_stack is None:
            return False
        extruder_stack = ExtruderManager.getInstance().getExtruderStack(extruder_index)
        if not extruder_stack:
            Logger.log("w", "Unable to find extruder for current machine with index %s", extruder_index)
            return False
        definitions = self._global_container_stack.definition.findDefinitions(key = key)
        if not definitions:
            Logger.log("w", "Could not find definition for key [%s] (2)", key)
            return False
        return self._settingIsOverwritingInheritance(key, extruder_stack)

    @pyqtSlot(str, str, result = "QStringList")
    def getOverridesForExtruder(self, key: str, extruder_index: str) -> List[str]:
        if self._global_container_stack is None:
            return []

        result = []  # type: List[str]
        extruder_stack = ExtruderManager.getInstance().getExtruderStack(extruder_index)
        if not extruder_stack:
            Logger.log("w", "Unable to find extruder for current machine with index %s", extruder_index)
            return result

        definitions = self._global_container_stack.definition.findDefinitions(key = key)
        if not definitions:
            Logger.log("w", "Could not find definition for key [%s] (2)", key)
            return result

        if self._active_container_stack is None:
            return result

        all_keys = None  # type: Optional[Set[str]]
        containers = None  # type: Optional[List[ContainerInterface]]
        for child_key in definitions[0].getAllKeys():
            if extruder_stack.getProperty(child_key, "state") != InstanceState.User:
                continue
            if all_keys is None:
                all_keys = self._active_container_stack.getAllKeys()
            if containers is None:
                containers = self._flattenStackContainers(extruder_stack)
            if self._userSettingIsOverwritingInheritance(child_key, extruder_stack, all_keys, containers):
                result.append(child_key)

        return result

    @pyqtSlot(str)
    def manualRemoveOverride(self, key: str) -> None:
        if key in self._settings_with_inheritance_warning:
            self._settings_with_inheritance_warning.remove(key)
            self.settingsWithIntheritanceChanged.emit()

    @pyqtSlot()
    def scheduleUpdate(self) -> None:
        self._update_timer.start()

    def _onActiveExtruderChanged(self) -> None:
        new_active_stack = ExtruderManager.getInstance().getActiveExtruderStack()
        if not new_active_stack:
            self._active_container_stack = None
            return

        if new_active_stack != self._active_container_stack:  # Check if changed
            if self._active_container_stack:  # Disconnect signal from old container (if any)
                self._active_container_stack.propertyChanged.disconnect(self._onPropertyChanged)
                self._active_container_stack.containersChanged.disconnect(self._onContainersChanged)

            self._active_container_stack = new_active_stack
            if self._active_container_stack is not None:
                self._active_container_stack.propertyChanged.connect(self._onPropertyChanged)
                self._active_container_stack.containersChanged.connect(self._onContainersChanged)
            self._update_timer.start()  # Ensure that the settings_with_inheritance_warning list is populated.

    def _onPropertyChanged(self, key: str, property_name: str) -> None:
        if (property_name == "value" or property_name == "enabled") and self._global_container_stack:
            definitions = self._global_container_stack.definition.findDefinitions(key = key)  # type: List["SettingDefinition"]
            if not definitions:
                return

            has_overwritten_inheritance = self._settingIsOverwritingInheritance(key)

            settings_with_inheritance_warning_changed = False

            # Check if the setting needs to be in the list.
            key_in_warnings = key in self._settings_with_inheritance_warning
            if not key_in_warnings and has_overwritten_inheritance:
                self._settings_with_inheritance_warning.append(key)
                settings_with_inheritance_warning_changed = True
            elif key_in_warnings and not has_overwritten_inheritance:
                self._settings_with_inheritance_warning.remove(key)
                settings_with_inheritance_warning_changed = True

            parent = definitions[0].parent
            # Find the topmost parent (Assumed to be a category)
            if parent is not None:
                while parent.parent is not None:
                    parent = parent.parent
            else:
                parent = definitions[0]  # Already at a category

            parent_in_warnings = parent.key in self._settings_with_inheritance_warning
            if not parent_in_warnings and has_overwritten_inheritance:
                # Category was not in the list yet, so needs to be added now.
                self._settings_with_inheritance_warning.append(parent.key)
                settings_with_inheritance_warning_changed = True

            elif parent_in_warnings and not has_overwritten_inheritance:
                # Category was in the list and one of it's settings is not overwritten.
                if not self._recursiveCheck(parent):  # Check if any of it's children have overwritten inheritance.
                    self._settings_with_inheritance_warning.remove(parent.key)
                    settings_with_inheritance_warning_changed = True

            # Emit the signal if there was any change to the list.
            if settings_with_inheritance_warning_changed:
                self.settingsWithIntheritanceChanged.emit()

    def _recursiveCheck(self, definition: "SettingDefinition", warning_set: Optional[Set[str]] = None) -> bool:
        if warning_set is None:
            if not self._settings_with_inheritance_warning:
                return False
            warning_set = set(self._settings_with_inheritance_warning)
        for child in definition.children:
            if child.key in warning_set:
                return True
            if child.children and self._recursiveCheck(child, warning_set):
                return True
        return False

    @staticmethod
    def _flattenStackContainers(stack: Optional[ContainerStack]) -> List[ContainerInterface]:
        containers = []  # type: List[ContainerInterface]
        while stack:
            containers.extend(stack.getContainers())
            stack = stack.getNextStack()
        return containers

    @pyqtProperty("QVariantList", notify = settingsWithIntheritanceChanged)
    def settingsWithInheritanceWarning(self) -> List[str]:
        return self._settings_with_inheritance_warning

    def _userSettingIsOverwritingInheritance(
        self,
        key: str,
        stack: ContainerStack,
        all_keys: Optional[Set[str]] = None,
        containers: Optional[List[ContainerInterface]] = None,
    ) -> bool:
        """Check if a setting known as having a User state has an inheritance function that is overwritten"""

        # If a setting is not enabled, don't label it as overwritten (It's never visible anyway).
        if not stack.getProperty(key, "enabled"):
            return False

        user_container = stack.getTop()
        # Also check if the top container is not a setting function (this happens if the inheritance is restored).

        if user_container and isinstance(user_container.getProperty(key, "value"), SettingFunction):
            return False

        if containers is None:
            containers = self._flattenStackContainers(stack)

        has_non_function_value = False
        for container in containers:
            try:
                value = container.getProperty(key, "value")
            except AttributeError:
                continue
            if value is not None:
                # If a setting doesn't use any keys, it won't change it's value, so treat it as if it's a fixed value
                if isinstance(value, SettingFunction):
                    if not all_keys:
                        all_keys = self._active_container_stack.getAllKeys()
                    for setting_key in value.getUsedSettingKeys():
                        if setting_key in all_keys:
                            # There is a setting function somewhere, stop looking deeper.
                            return has_non_function_value
                has_non_function_value = True
        return False

    def _settingIsOverwritingInheritance(self, key: str, stack: ContainerStack = None) -> bool:
        """Check if a setting has an inheritance function that is overwritten"""

        if not stack:
            stack = self._active_container_stack
        if not stack:  # No active container stack yet!
            return False

        if self._active_container_stack is None:
            return False

        has_user_state = stack.getProperty(key, "state") == InstanceState.User

        if not has_user_state:
            return False

        return self._userSettingIsOverwritingInheritance(key, stack)

    def _update(self) -> None:
        self._settings_with_inheritance_warning = []  # Reset previous data.

        # Make sure that the GlobalStack is not None. sometimes the globalContainerChanged signal gets here late.
        if self._global_container_stack is None or self._active_container_stack is None:
            return

        # Check all user setting keys that we know of and see if they are overridden.
        user_keys = self._active_container_stack.getAllKeysWithUserState()
        if user_keys:
            all_keys = self._active_container_stack.getAllKeys()
            containers = self._flattenStackContainers(self._active_container_stack)
            for setting_key in user_keys:
                if self._userSettingIsOverwritingInheritance(setting_key, self._active_container_stack, all_keys, containers):
                    self._settings_with_inheritance_warning.append(setting_key)

        # Check all the categories if any of their children have their inheritance overwritten.
        if self._settings_with_inheritance_warning:
            definition_container = self._global_container_stack.definition
            seen_categories = set()  # type: Set[str]
            unresolved_keys = set()  # type: Set[str]
            for setting_key in tuple(self._settings_with_inheritance_warning):
                definitions = definition_container.findDefinitions(key = setting_key)
                if not definitions:
                    unresolved_keys.add(setting_key)
                    continue
                parent = definitions[0].parent
                while parent is not None:
                    if parent.type == "category" and parent.key not in seen_categories:
                        seen_categories.add(parent.key)
                        self._settings_with_inheritance_warning.append(parent.key)
                    parent = parent.parent

            # Nested plugin settings can be present in the category tree but missing from the key index.
            if unresolved_keys:
                for category in definition_container.findDefinitions(type = "category"):
                    if category.key not in seen_categories and self._recursiveCheck(category, unresolved_keys):
                        self._settings_with_inheritance_warning.append(category.key)

        # Notify others that things have changed.
        self.settingsWithIntheritanceChanged.emit()

    def _onGlobalContainerChanged(self) -> None:
        if self._global_container_stack:
            self._global_container_stack.propertyChanged.disconnect(self._onPropertyChanged)
            self._global_container_stack.containersChanged.disconnect(self._onContainersChanged)
        self._global_container_stack = Application.getInstance().getGlobalContainerStack()
        if self._global_container_stack:
            self._global_container_stack.containersChanged.connect(self._onContainersChanged)
            self._global_container_stack.propertyChanged.connect(self._onPropertyChanged)
        self._onActiveExtruderChanged()

    def _onContainersChanged(self, container):
        self._update_timer.start()

    @staticmethod
    def createSettingInheritanceManager(engine=None, script_engine=None):
        return SettingInheritanceManager()
