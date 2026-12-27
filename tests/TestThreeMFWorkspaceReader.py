# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from importlib import import_module
from unittest.mock import patch

import pytest

from UM.Settings.InstanceContainer import InstanceContainer
from UM.Settings.SettingDefinition import SettingDefinition
from UM.Settings.SettingInstance import SettingInstance

ThreeMFWorkspaceReader = import_module("plugins.3MFReader.ThreeMFWorkspaceReader").ThreeMFWorkspaceReader


def _profile(position, **overrides):
    container = InstanceContainer("profile_" + str(position))
    if position is not None:
        container.setMetaDataEntry("position", position)
    for key, value in overrides.items():
        definition = SettingDefinition(key)
        definition.deserialize({"type": "float", "label": key, "description": key})
        instance = SettingInstance(definition, container)
        with patch("UM.Application.Application.getInstance"):
            instance.setProperty("value", value)
        container.addInstance(instance)
    return container


def test_matching_profile_in_different_order():
    saved = [_profile(None, layer_height = 0.16), _profile("0", infill_sparse_density = 24), _profile("1")]
    project = [_profile("1"), _profile(None, layer_height = "0.16"), _profile("0", infill_sparse_density = "24")]
    saved[0].setMetaDataEntry("setting_version", 27)
    project[1].setMetaDataEntry("setting_version", "27")

    assert not ThreeMFWorkspaceReader._hasQualityChangesConflict(saved, project)


@pytest.mark.parametrize("second_extruder", [{"infill_sparse_density": 24}, {}])
def test_conflicting_second_extruder(second_extruder):
    saved = [_profile(None), _profile("0", infill_sparse_density = 24), _profile("1", infill_sparse_density = 36)]
    project = [_profile(None), _profile("0", infill_sparse_density = 24), _profile("1", **second_extruder)]

    assert ThreeMFWorkspaceReader._hasQualityChangesConflict(saved, project)
