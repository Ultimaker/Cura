# Copyright (c) 2020 Ultimaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.

from typing import Any, Dict, Optional

from UM.Application import Application
from UM.Decorators import override
from UM.Settings.ContainerStack import ContainerStack
from UM.Settings.DefinitionContainer import DefinitionContainer
from UM.Settings.EmptyInstanceContainer import EmptyInstanceContainer
from UM.Settings.InstanceContainer import InstanceContainer
from UM.Settings.Interfaces import PropertyEvaluationContext
from UM.Settings.SettingInstance import InstanceState

from .CuraContainerStack import CuraContainerStack
from .ExtruderStack import ExtruderStack
from .GlobalStack import GlobalStack


_STANDARD_STACKS = (ContainerStack, ExtruderStack, GlobalStack)
_STANDARD_READERS = (InstanceContainer.getProperty, EmptyInstanceContainer.getProperty, DefinitionContainer.getProperty)


class PerObjectContainerStack(CuraContainerStack):
    def isSupportMesh(self, can_skip_support: Dict[ContainerStack, bool]) -> bool:
        """Read explicit booleans locally and share disabled defaults for one scene scan."""
        user = self._containers[0]
        if type(user) is not InstanceContainer:
            return self.getProperty("support_mesh", "value")

        # Keyword arguments bypass Uranium's positional cache. Read live values
        # because addInstance can signal before insertion and edits can happen in place.
        if user.getNumInstances():
            value = user.getProperty("support_mesh", "value", context = None)
            if value is not None:
                # Only an explicit user value takes precedence over an extruder limit.
                if (type(value) is bool and user.hasProperty("support_mesh", "value")
                        and user.getProperty("support_mesh", "state") == InstanceState.User
                        and Application.getInstance().getGlobalContainerStack()):
                    return value
                return self.getProperty("support_mesh", "value")
        elif getattr(user, "_cached_values", True):
            # Skip the keyword lookup on empty containers. Ask Uranium when lazy
            # values are pending or its cache layout is unknown.
            if user.hasProperty("support_mesh", property_name = "value"):
                return self.getProperty("support_mesh", "value")

        parent = self.getNextStack()
        if parent is None or type(parent) not in _STANDARD_STACKS:
            return self.getProperty("support_mesh", "value")
        for layer in self._containers[1:]:
            if type(layer) is not EmptyInstanceContainer:
                return self.getProperty("support_mesh", "value")

        if parent not in can_skip_support:
            can_skip_support[parent] = self._inheritsDisabledSupport(parent)
        if can_skip_support[parent]:
            return False
        return self.getProperty("support_mesh", "value")

    def _inheritsDisabledSupport(self, parent: ContainerStack) -> bool:
        # Custom providers can return a different raw value for each object.
        stack: Optional[ContainerStack] = parent
        seen = set()
        while stack is not None:
            if type(stack) not in _STANDARD_STACKS or stack in seen:
                return False
            seen.add(stack)
            for layer in stack.getContainers():
                if getattr(type(layer), "getProperty", None) not in _STANDARD_READERS:
                    return False
            stack = stack.getNextStack()

        # Expressions and extruder limits can make an inherited value depend on the object.
        context = PropertyEvaluationContext(self)
        return (parent.getRawProperty("support_mesh", "limit_to_extruder", context = context) in (None, "-1")
                and parent.getRawProperty("support_mesh", "value", context = context) is False)

    def isDirty(self):
        # This stack should never be auto saved, so always return that there is nothing to save. 
        return False

    @override(CuraContainerStack)
    def getProperty(self, key: str, property_name: str, context: Optional[PropertyEvaluationContext] = None) -> Any:
        if context is None:
            context = PropertyEvaluationContext()
        context.pushContainer(self)

        global_stack = Application.getInstance().getGlobalContainerStack()
        if not global_stack:
            return None

        # Return the user defined value if present, otherwise, evaluate the value according to the default routine.
        if self.getContainer(0).hasProperty(key, property_name):
            if self.getContainer(0).getProperty(key, "state") == InstanceState.User:
                result = super().getProperty(key, property_name, context)
                context.popContainer()
                return result

        # Handle the "limit_to_extruder" property.
        limit_to_extruder = super().getProperty(key, "limit_to_extruder", context)
        if limit_to_extruder is not None:
            limit_to_extruder = str(limit_to_extruder)

        # if this stack has the limit_to_extruder "not overridden", use the original limit_to_extruder as the current
        # limit_to_extruder, so the values retrieved will be from the perspective of the original limit_to_extruder
        # stack.
        if limit_to_extruder == "-1":
            if "original_limit_to_extruder" in context.context:
                limit_to_extruder = context.context["original_limit_to_extruder"]

        if limit_to_extruder is not None and limit_to_extruder != "-1" and int(limit_to_extruder) <= len(global_stack.extruderList):
            # set the original limit_to_extruder if this is the first stack that has a non-overridden limit_to_extruder
            if "original_limit_to_extruder" not in context.context:
                context.context["original_limit_to_extruder"] = limit_to_extruder

            if super().getProperty(key, "settable_per_extruder", context):
                result = global_stack.extruderList[int(limit_to_extruder)].getProperty(key, property_name, context)
                if result is not None:
                    context.popContainer()
                    return result

        result = super().getProperty(key, property_name, context)
        context.popContainer()
        return result

    @override(CuraContainerStack)
    def setNextStack(self, stack: CuraContainerStack) -> None:
        super().setNextStack(stack)

        # trigger signal to re-evaluate all default settings
        for key in self.getContainer(0).getAllKeys():
            # only evaluate default settings
            if self.getContainer(0).getProperty(key, "state") != InstanceState.Default:
                continue

            self._collectPropertyChanges(key, "value")
        self._emitCollectedPropertyChanges()
