# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import DEFAULT, Mock, call, patch

import pytest
from PyQt6.QtCore import QCoreApplication, QObject, QRect, Qt, pyqtSignal

from cura.CuraApplication import CuraApplication
from cura.UI import WindowRecovery


@pytest.fixture
def desktop():
    app = Mock()
    app.queryKeyboardModifiers.return_value = Qt.KeyboardModifier.NoModifier
    app.primaryScreen().availableGeometry.return_value = QRect(0, 40, 1200, 680)
    app.getMainWindow().geometry.return_value = QRect(-1614, 100, 1280, 720)
    app.getMainWindow().windowState.return_value = Qt.WindowState.WindowNoState
    return app


class FrameSource(QObject):
    frameSwapped = pyqtSignal()


@pytest.mark.parametrize("left, maximized", [(-1614, False), (2251, True)])
def test_restoreAfterFirstFrame(desktop, left, maximized):
    window = desktop.getMainWindow()
    event_loop = QCoreApplication.instance() or QCoreApplication([])
    frames = FrameSource()
    window.frameSwapped = frames.frameSwapped
    saved = QRect(left, 100, 1280, 720)
    window.geometry.return_value = saved
    if maximized:
        window.windowState.return_value = Qt.WindowState.WindowMaximized

    with patch.object(WindowRecovery, "_isNahimicRunning", return_value = True):
        WindowRecovery.prepareWindowForStartup(desktop, False)

    window.setGeometry.assert_called_once()
    assert desktop.primaryScreen().availableGeometry().contains(window.setGeometry.call_args.args[0])
    window.showMaximized.assert_not_called()

    window.reset_mock()
    frames.frameSwapped.emit()
    frames.frameSwapped.emit()
    window.setGeometry.assert_not_called()
    event_loop.processEvents()
    if maximized:
        assert window.method_calls == [call.showNormal(), call.setGeometry(saved), call.showMaximized()]
    else:
        assert window.method_calls == [call.setGeometry(saved)]


def test_monitorRemovedDuringStartup(desktop):
    window = desktop.getMainWindow()
    with patch.object(WindowRecovery, "_isNahimicRunning", return_value = True):
        WindowRecovery.prepareWindowForStartup(desktop, False)

    desktop.screenAt.return_value = None
    window.frameSwapped.connect.call_args.args[0]()
    window.setGeometry.assert_called_once()
    assert desktop.primaryScreen().availableGeometry().contains(window.setGeometry.call_args.args[0])


@pytest.mark.parametrize("primary, running", [(True, True), (False, False)])
def test_unaffectedStartup(desktop, primary, running):
    if primary:
        desktop.screenAt.return_value = desktop.primaryScreen()
    with patch.object(WindowRecovery, "_isNahimicRunning", return_value = running), patch.object(WindowRecovery, "QMessageBox") as dialog:
        reset = WindowRecovery.confirmWindowReset(desktop)
        WindowRecovery.prepareWindowForStartup(desktop, reset)

    dialog.assert_not_called()
    desktop.getMainWindow().setGeometry.assert_not_called()
    desktop.getMainWindow().frameSwapped.connect.assert_not_called()


@pytest.mark.parametrize("accept", [True, False])
def test_manualRecovery(desktop, accept):
    window = desktop.getMainWindow()
    desktop.queryKeyboardModifiers.return_value = Qt.KeyboardModifier.ShiftModifier
    desktop.screenAt.return_value = None  # Mostly off screen
    desktop.getBuildVolume().getDiagonalSize.return_value = 375

    def answer():
        # Once the QML is loaded, the main window opens at its saved position while the dialog is still waiting.
        desktop.initializeEngine.assert_not_called()
        return buttons.Yes if accept else buttons.No

    with patch.object(WindowRecovery, "QMessageBox") as dialog, \
            patch.multiple("cura.CuraApplication", Camera = DEFAULT, CameraAnimation = DEFAULT, Platform = DEFAULT, PlatformPhysics = DEFAULT, Resources = DEFAULT, Selection = DEFAULT):
        buttons = dialog.StandardButton
        dialog.return_value.exec.side_effect = answer
        CuraApplication.runWithGUI(desktop)

    dialog.return_value.exec.assert_called_once()
    desktop.initializeEngine.assert_called_once()

    if accept:
        window.setWindowState.assert_called_once_with(Qt.WindowState.WindowNoState)
        bounds = window.setGeometry.call_args.args[0]
        assert desktop.primaryScreen().availableGeometry().contains(bounds, True)
    else:
        window.setGeometry.assert_not_called()
    window.frameSwapped.connect.assert_not_called()
