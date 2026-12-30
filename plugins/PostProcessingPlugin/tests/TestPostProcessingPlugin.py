# Copyright (c) 2020 Ultimaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.

import os
import sys
from unittest.mock import patch, MagicMock

import pytest

from UM.PluginRegistry import PluginRegistry
from UM.Resources import Resources
from UM.Trust import Trust
from ..PostProcessingPlugin import PostProcessingPlugin

# not sure if needed
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

""" In this file, community refers to regular Cura for makers."""

mock_plugin_registry = MagicMock()
mock_plugin_registry.getPluginPath = MagicMock(return_value = "mocked_plugin_path")


# noinspection PyProtectedMember
@patch("cura.ApplicationMetadata.IsEnterpriseVersion", False)
def test_community_user_script_allowed():
    assert PostProcessingPlugin._isScriptAllowed("blaat.py")


# noinspection PyProtectedMember
@patch("cura.ApplicationMetadata.IsEnterpriseVersion", False)
def test_community_bundled_script_allowed():
    assert PostProcessingPlugin._isScriptAllowed(_bundled_file_path())


# noinspection PyProtectedMember
@patch("cura.ApplicationMetadata.IsEnterpriseVersion", True)
@patch.object(PluginRegistry, "getInstance", return_value=mock_plugin_registry)
def test_enterprise_unsigned_user_script_not_allowed(plugin_registry):
    assert not PostProcessingPlugin._isScriptAllowed("blaat.py")

# noinspection PyProtectedMember
@patch("cura.ApplicationMetadata.IsEnterpriseVersion", True)
@patch.object(PluginRegistry, "getInstance", return_value=mock_plugin_registry)
def test_enterprise_signed_user_script_allowed(plugin_registry):
    mocked_trust = MagicMock()
    mocked_trust.signedFileCheck = MagicMock(return_value=True)

    plugin_registry.getPluginPath = MagicMock(return_value="mocked_plugin_path")

    with patch.object(Trust, "signatureFileExistsFor", return_value = True):
        with patch("UM.Trust.Trust.getInstanceOrNone", return_value=mocked_trust):
            assert PostProcessingPlugin._isScriptAllowed("mocked_plugin_path/scripts/blaat.py")


class _TextScript:
    """A script with a single text setting."""

    def __init__(self):
        self.text = ""
        self._instance = MagicMock()
        self._instance.setProperty = lambda key, name, value: setattr(self, key, value)

    def initialize(self):
        pass

    def getSettingData(self):
        return {"key": "TextScript", "settings": {"text": {}}}

    def getSettingValueByKey(self, key):
        return getattr(self, key)


@pytest.fixture
def stored_scripts_plugin():
    """A plug-in that stores its scripts in the metadata of a mocked global stack."""
    metadata = {}
    stack = MagicMock()
    stack.getMetaData = lambda: metadata
    stack.getMetaDataEntry = metadata.get
    stack.setMetaDataEntry = metadata.__setitem__
    application = MagicMock()
    application.getGlobalContainerStack = MagicMock(return_value = stack)
    with patch("UM.Application.Application.getInstance", return_value = application):
        with patch("cura.CuraApplication.CuraApplication.getInstance", return_value = application):
            with patch.object(PostProcessingPlugin, "loadAllScripts"):
                plugin = PostProcessingPlugin()
                plugin._loaded_scripts = {"TextScript": _TextScript}
                yield plugin


@pytest.mark.parametrize("text", [
    "",
    "M117 Progress ",
    " M117",
    "  ",
    "speed = 100% [fast]",
    "G91\n; Lift the nozzle\n  G1 Z10\n\n# Done\nG90\n"
])
def test_restore_script_keeps_text(stored_scripts_plugin, text):
    script = _TextScript()
    script.text = text
    stored_scripts_plugin._script_list = [script]

    stored_scripts_plugin.writeScriptsToStack()
    stored_scripts_plugin._restoreScriptInforFromMetadata()

    assert [restored.text for restored in stored_scripts_plugin._script_list] == [text]


@pytest.mark.parametrize("damaged", ["text = no script", r"[TextScript]\\\ntext"])
def test_restore_script_skips_damaged_entry(stored_scripts_plugin, damaged):
    metadata = stored_scripts_plugin._global_container_stack.getMetaData()
    metadata["post_processing_scripts"] = damaged + "\n" + r"[TextScript]\\\ntext = intact\\\n\\\n"

    stored_scripts_plugin._restoreScriptInforFromMetadata()

    assert [restored.text for restored in stored_scripts_plugin._script_list] == ["intact"]


# noinspection PyProtectedMember
@patch("cura.ApplicationMetadata.IsEnterpriseVersion", False)
def test_enterprise_bundled_script_allowed():
    assert PostProcessingPlugin._isScriptAllowed(_bundled_file_path())


def _bundled_file_path():
    return os.path.join(
        Resources.getStoragePath(Resources.Resources) + "scripts/blaat.py"
    )
