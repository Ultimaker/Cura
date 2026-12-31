# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import os
from unittest.mock import patch

import pytest

from cura.CuraApplication import CuraApplication
from UM.Platform import Platform


class QtStarts(Exception):
    pass


@pytest.mark.skipif(not Platform.isLinux(), reason = "Only Linux has different kinds of file dialogs.")
@pytest.mark.parametrize("theme, desktop_has_dialogs, expected_theme", [
    ("xdgdesktopportal", True, "xdgdesktopportal"),
    ("xdgdesktopportal", False, "gtk3"),
    ("kde", False, "kde"),  # Not the setting of the AppImage, so leave it alone.
])
def test_fileDialogs(theme, desktop_has_dialogs, expected_theme):
    from PyQt6.QtDBus import QDBusMessage

    def answer(message):
        assert message.service() == "org.freedesktop.portal.Desktop"
        assert message.arguments() == ["org.freedesktop.portal.FileChooser", "version"]
        if desktop_has_dialogs:
            return message.createReply([4])
        return message.createErrorReply("org.freedesktop.DBus.Error.ServiceUnknown", "The name was not provided by any .service files")

    # Qt reads the theme while its application object is made, so stop there and see which theme it would get.
    with patch.dict(os.environ, {"QT_QPA_PLATFORMTHEME": theme}), \
            patch("PyQt6.QtDBus.QDBusConnection.sessionBus") as session_bus, \
            patch("UM.Qt.QtApplication.QtApplication.__init__", side_effect = QtStarts):
        session_bus.return_value.call.side_effect = answer
        with pytest.raises(QtStarts):
            CuraApplication()

        assert os.environ["QT_QPA_PLATFORMTHEME"] == expected_theme
