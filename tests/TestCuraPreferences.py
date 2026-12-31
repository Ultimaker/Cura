# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from configparser import ConfigParser
from unittest.mock import MagicMock, patch

from UM.Preferences import Preferences
from cura.CuraApplication import CuraApplication


def openInstance(path):
    app = MagicMock()
    app._enable_save = True
    app._preferences_filename = str(path)
    app._preferences = Preferences()
    app._preferences.addPreference("general/language", "en_US")
    app._preferences.addPreference("view/invert_zoom", False)
    app._preferences.addPreference("view/center_on_select", False)
    app._last_preferences = ConfigParser(interpolation = None)
    if path.exists():
        app._preferences.readFromFile(str(path))
        app._last_preferences.read(path, encoding = "utf-8")
    return app


def test_savePreferencesFromMultipleInstances(tmp_path):
    path = tmp_path / "cura.cfg"
    initial = openInstance(path)
    initial._preferences.setValue("view/invert_zoom", True)
    CuraApplication.savePreferences(initial)

    first = openInstance(path)
    second = openInstance(path)
    first._preferences.resetPreference("view/invert_zoom")
    first._preferences.setValue("view/center_on_select", True)
    CuraApplication.savePreferences(first)
    second._preferences.setValue("general/language", "nl_NL")
    CuraApplication.savePreferences(second)

    reopened = openInstance(path)
    assert reopened._preferences.getValue("view/invert_zoom") is False
    assert reopened._preferences.getValue("view/center_on_select") is True
    # A second save at shutdown must not undo another instance's later changes.
    CuraApplication.savePreferences(first)
    assert openInstance(path)._preferences.getValue("general/language") == "nl_NL"


def test_retryPreferenceSaveAfterReadError(tmp_path):
    path = tmp_path / "cura.cfg"
    first = openInstance(path)
    second = openInstance(path)
    first._preferences.setValue("view/invert_zoom", True)
    CuraApplication.savePreferences(first)
    second._preferences.setValue("general/language", "nl_NL")

    saved = path.read_bytes()
    with patch("cura.CuraApplication.open", side_effect = PermissionError):
        CuraApplication.savePreferences(second)

    assert path.read_bytes() == saved
    CuraApplication.savePreferences(second)
    reopened = openInstance(path)
    assert reopened._preferences.getValue("view/invert_zoom") is True
    assert reopened._preferences.getValue("general/language") == "nl_NL"
