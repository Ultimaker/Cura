# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import pytest

from UM.Signal import Signal
from cura.TaskManagement.OnExitCallbackManager import OnExitCallbackManager


@pytest.mark.parametrize("success", [True, False])
def test_exitDuringLocalSave(application, success):
    application.callLater.side_effect = lambda callback: callback()
    device = application.getOutputDeviceManager().getOutputDevice("local_file")
    device._writing = True
    device.writeSuccess = Signal(Signal.Direct)
    device.writeError = Signal(Signal.Direct)
    manager = OnExitCallbackManager(application)

    # A second close request must not bypass the save or schedule another exit.
    for _ in range(2):
        manager.resetCurrentState()
        manager.triggerNextCallback()
        assert not manager.getIsAllChecksPassed()
        application.closeApplication.assert_not_called()

    device._writing = False
    if success:
        device.writeSuccess.emit(device)
    else:
        device.writeError.emit(device)
        # A later successful save must not revive a cancelled exit.
        device.writeSuccess.emit(device)
        application.closeApplication.assert_not_called()
        manager.resetCurrentState()
        manager.triggerNextCallback()

    application.closeApplication.assert_called_once_with()
