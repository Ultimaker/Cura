# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import patch

import pytest

from UM.Settings.ContainerStack import ContainerStack
from UM.Settings.InstanceContainer import InstanceContainer
from UM.Settings.SettingDefinition import SettingDefinition
from UM.Settings.SettingInstance import SettingInstance
from UM.Settings.Validator import ValidatorState
from cura.CuraApplication import CuraApplication


@pytest.mark.parametrize("entry, expected, state", [
    ("25", "[25]", ValidatorState.Valid),
    ("-45, 90", "[-45, 90]", ValidatorState.Valid),
    ("[75, 50, 25]", "[75, 50, 25]", ValidatorState.Valid),
    ("[ ]", "[ ]", ValidatorState.Valid),
    ("", "[]", ValidatorState.Valid),
    ("[25", "[25", ValidatorState.Invalid),
    ("25]", "25]", ValidatorState.Invalid),
    ("10,", "10,", ValidatorState.Invalid),
    ("[10,,30]", "[10,,30]", ValidatorState.Invalid),
])
def test_integerListSetting(entry, expected, state):
    CuraApplication._initializeSettingDefinitions()
    definition = SettingDefinition("infill_angles")
    definition.deserialize({"type": "[int]", "label": "Infill Line Directions", "description": ""})
    container = InstanceContainer("user")
    container.addInstance(SettingInstance(definition, container))
    with patch("UM.Application.Application.getInstance"):
        container.setProperty(definition.key, "value", entry)

    stack = ContainerStack("test_stack")
    stack.addContainer(container)
    assert stack.getProperty(definition.key, "value") == expected
    assert stack.getProperty(definition.key, "validationState") == state
