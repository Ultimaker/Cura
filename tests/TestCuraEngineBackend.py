# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtCore import QCoreApplication

from UM.Application import Application
from cura.Settings.SettingOverrideDecorator import SettingOverrideDecorator
from plugins.CuraEngineBackend.CuraEngineBackend import CuraEngineBackend


@pytest.mark.parametrize("auto_slice", [True, False])
def test_relatedSettingChanges(application: MagicMock, auto_slice: bool) -> None:
    # Keep the Qt dispatcher alive for the auto-slice timer.
    _qt_app = QCoreApplication.instance() or QCoreApplication([])
    application.getPreferences().getValue.return_value = auto_slice
    application.getMultiBuildPlateModel().maxBuildPlate = 1
    root = application.getController().getScene().getRoot()
    root.callDecoration.return_value = None

    with patch.object(Application, "getInstance", return_value = application):
        backend = CuraEngineBackend()
        application.getBackend.return_value = backend
        with patch("cura.Settings.ExtruderManager.ExtruderManager.getInstance"):
            override = SettingOverrideDecorator(force_update = False)
        override.getStack().getProperty = MagicMock(return_value = False)
        backend._machine_error_checker = MagicMock(needToWaitForResult = True)
        queued = []
        application.callLater.side_effect = queued.append

        with patch.object(backend.processingProgress, "emit") as progress:
            # A change before a model is available must not suppress the next one.
            backend._onSettingChanged("layer_height", "value")
            assert not backend._build_plates_to_be_sliced
            root.callDecoration.side_effect = lambda name: True if name == "isSliceable" else None

            # One edit also changes the settings that depend on it.
            backend._onSettingChanged("infill_sparse_density", "value")
            assert backend._build_plates_to_be_sliced == [0, 1]
            backend._onSettingChanged("infill_line_distance", "value")
            backend._onSettingChanged("infill_line_distance", "validationState")
            # Each model receives inherited changes through its own settings stack.
            override._onSettingChanged("infill_sparse_density", "value")
            override._onSettingChanged("infill_line_distance", "value")
            progress.assert_called_once_with(0.0)
            assert not backend._change_timer.isActive()

            for callback in queued:
                callback()
            progress.reset_mock()
            backend._machine_error_checker.needToWaitForResult = False
            backend._onStackErrorCheckFinished()
            progress.assert_not_called()
            assert backend._change_timer.isActive() == auto_slice

            # An independent per-object edit still needs to invalidate the slice.
            progress.reset_mock()
            backend._change_timer.stop()
            override._onSettingChanged("wall_line_count", "value")
            progress.assert_called_once_with(0.0)
            assert backend._change_timer.isActive() == auto_slice
            backend._change_timer.stop()


def test_validationPreservesChangedPlate(application: MagicMock) -> None:
    _qt_app = QCoreApplication.instance() or QCoreApplication([])
    application.getPreferences().getValue.return_value = True
    application.getMultiBuildPlateModel().maxBuildPlate = 1
    root = application.getController().getScene().getRoot()
    root.callDecoration.side_effect = {"isSliceable": True, "getBuildPlateNumber": 1}.get

    with patch.object(Application, "getInstance", return_value = application):
        backend = CuraEngineBackend()
        backend._machine_error_checker = MagicMock(needToWaitForResult = True)
        backend._onSceneChanged(root)
        assert backend._build_plates_to_be_sliced == [1]
        assert not backend._change_timer.isActive()

        backend._machine_error_checker.needToWaitForResult = False
        backend._onStackErrorCheckFinished()
        assert backend._build_plates_to_be_sliced == [1]
        assert backend._change_timer.isActive()
        backend._change_timer.stop()


def test_validationDoesNotInterruptActiveSlice(application):
    _qt_app = QCoreApplication.instance() or QCoreApplication([])
    application.getPreferences().getValue.return_value = True
    application.getMultiBuildPlateModel().maxBuildPlate = 1
    root = application.getController().getScene().getRoot()
    root.callDecoration.side_effect = lambda name: True if name == "isSliceable" else None

    with patch.object(Application, "getInstance", return_value = application):
        backend = CuraEngineBackend()
        backend._machine_error_checker = MagicMock(needToWaitForResult = False)
        backend._onStackErrorCheckFinished()
        assert not backend._change_timer.isActive()

        backend._onSettingChanged("layer_height", "value")
        assert backend._change_timer.isActive()
        backend._change_timer.stop()
        backend._build_plates_to_be_sliced.pop(0)
        backend._slicing = True

        with patch.object(backend, "_createSocket") as restart:
            backend._onStackErrorCheckFinished()
            assert backend._slicing
            restart.assert_not_called()
            # Even in the same batch, an actual edit must cancel a newly started slice.
            backend._onSettingChanged("layer_height", "value")
            restart.assert_called_once()
            assert not backend._slicing
            assert sorted(backend._build_plates_to_be_sliced) == [0, 1]
            backend._change_timer.stop()
