# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import Mock, patch

import pytest
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtWidgets import QMessageBox

from UM.Preferences import Preferences
from cura.UI import WindowRecovery


@pytest.fixture
def desktop():
    app = Mock()
    preferences = Preferences()
    preferences.deserialize("[general]\nversion = 7\nwindow_left = -1614\nwindow_top = 100\nwindow_state = 2\n"
                            "restore_window_geometry = True\n[cura]\nactive_machine = test_printer\n")
    app.getPreferences.return_value = preferences
    primary = app.primaryScreen.return_value
    primary.availableGeometry.return_value = QRect(0, 40, 1200, 680)
    secondary = Mock()
    app.screens.return_value = [primary, secondary]
    app.screenAt.side_effect = lambda point: primary if primary.availableGeometry().contains(point) else secondary
    app.queryKeyboardModifiers.return_value = Qt.KeyboardModifier.NoModifier
    return app


@pytest.fixture
def dialog():
    with patch.object(WindowRecovery, "QMessageBox") as box, patch.object(WindowRecovery, "QCheckBox") as checkbox:
        box.StandardButton = QMessageBox.StandardButton
        box.return_value.exec.return_value = QMessageBox.StandardButton.Yes
        box.return_value.checkBox.return_value = checkbox.return_value
        checkbox.return_value.isChecked.return_value = False
        yield box.return_value


@pytest.mark.parametrize("left", [-1614, 2251])
def test_recoverMaximizedSecondaryWindow(desktop, dialog, left):
    preferences = desktop.getPreferences()
    preferences.setValue("general/window_left", left)
    with patch.object(WindowRecovery, "_isNahimicRunning", return_value = True):
        WindowRecovery.offerWindowRecovery(desktop)

    bounds = QRect(*(preferences.getValue("general/window_" + key) for key in ("left", "top", "width", "height")))
    assert desktop.primaryScreen().availableGeometry().contains(bounds, True)
    assert preferences.getValue("general/window_state") == Qt.WindowState.WindowNoState.value
    assert preferences.getValue("general/restore_window_geometry") is True
    assert preferences.getValue("cura/active_machine") == "test_printer"


def test_manualRecoveryOnSingleScreen(desktop, dialog):
    desktop.screens.return_value = [desktop.primaryScreen()]
    desktop.queryKeyboardModifiers.return_value = Qt.KeyboardModifier.ShiftModifier
    with patch.object(WindowRecovery, "_isNahimicRunning") as service:
        WindowRecovery.offerWindowRecovery(desktop)
    service.assert_not_called()
    assert desktop.getPreferences().getValue("general/window_left") >= 0


@pytest.mark.parametrize("left, restore, running, prompt", [
    (50, True, True, False),
    (-1614, False, True, False),
    (-1614, True, False, False),
    (-1614, True, True, True),
])
def test_keepLayout(desktop, dialog, left, restore, running, prompt):
    preferences = desktop.getPreferences()
    preferences.setValue("general/window_left", left)
    preferences.setValue("general/restore_window_geometry", restore)
    dialog.exec.return_value = QMessageBox.StandardButton.No
    with patch.object(WindowRecovery, "_isNahimicRunning", return_value = running):
        WindowRecovery.offerWindowRecovery(desktop)
    assert dialog.exec.called is prompt
    assert preferences.getValue("general/window_left") == left
    assert int(preferences.getValue("general/window_state")) == Qt.WindowState.WindowMaximized.value
    assert preferences.getValue("general/restore_window_geometry") is restore


def test_suppressAutomaticPromptButAllowShift(desktop, dialog):
    dialog.exec.return_value = QMessageBox.StandardButton.No
    dialog.checkBox.return_value.isChecked.return_value = True
    with patch.object(WindowRecovery, "_isNahimicRunning", return_value = True):
        WindowRecovery.offerWindowRecovery(desktop)
        WindowRecovery.offerWindowRecovery(desktop)
        dialog.exec.assert_called_once()

        desktop.queryKeyboardModifiers.return_value = Qt.KeyboardModifier.ShiftModifier
        dialog.exec.return_value = QMessageBox.StandardButton.Yes
        WindowRecovery.offerWindowRecovery(desktop)
        assert desktop.getPreferences().getValue("general/window_left") >= 0
