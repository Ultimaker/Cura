# Cura is released under the terms of the LGPLv3 or higher.

import sys
from unittest.mock import Mock, patch

import pytest

if sys.platform != "win32":
    pytest.skip("Windows drive ejection", allow_module_level = True)

import ctypes
from plugins.RemovableDriveOutputDevice import WindowsRemovableDrivePlugin as windows
from plugins.RemovableDriveOutputDevice.RemovableDriveOutputDevice import RemovableDriveOutputDevice


@pytest.fixture
def drive():
    return RemovableDriveOutputDevice("E:/", "SD card")


@pytest.fixture
def plugin():
    with patch("UM.Application.Application.getInstance"):
        return windows.WindowsRemovableDrivePlugin()


@pytest.fixture
def winapi():
    with patch.object(windows, "ctypes", wraps = ctypes) as api:
        api.windll = Mock()
        kernel = api.windll.kernel32
        kernel.CreateFileA.return_value = 42
        kernel.DeviceIoControl.return_value = 0
        kernel.GetDriveTypeW.return_value = windows.DRIVE_REMOVABLE
        api.WinError.return_value = ctypes.WinError(50)  # ERROR_NOT_SUPPORTED
        yield api


@pytest.mark.parametrize("open_failed", [False, True])
def test_ejectViaExplorer(plugin, drive, winapi, open_failed):
    kernel = winapi.windll.kernel32
    if open_failed:
        kernel.CreateFileA.return_value = -1
        winapi.WinError.return_value = ctypes.WinError(5)  # ERROR_ACCESS_DENIED

    def eject(request):
        if not open_failed:
            kernel.CloseHandle.assert_called_once_with(42)
        assert request._obj.lpVerb == "eject"
        assert request._obj.lpFile == "E:\\"
        return True

    winapi.windll.shell32.ShellExecuteExW.side_effect = eject
    kernel.GetVolumeInformationW.return_value = 0
    winapi.GetLastError.return_value = 21  # ERROR_NOT_READY (empty reader)
    assert plugin.ejectDevice(drive)
    winapi.windll.shell32.ShellExecuteExW.assert_called_once()


@pytest.mark.parametrize("accepted, mounted, error", [
    (False, False, 21),  # Shell rejected the request
    (True, True, 0),     # Drive is still mounted
    (True, False, 5),    # Access denied does not confirm removal
])
def test_ejectNotConfirmed(plugin, drive, winapi, accepted, mounted, error):
    winapi.windll.shell32.ShellExecuteExW.return_value = accepted
    winapi.windll.kernel32.GetVolumeInformationW.return_value = mounted
    winapi.GetLastError.return_value = error
    assert not plugin.ejectDevice(drive)
    winapi.windll.shell32.ShellExecuteExW.assert_called_once()


@pytest.mark.parametrize("success", [True, False])
def test_directEjectOrSharingViolation(plugin, drive, winapi, success):
    winapi.windll.kernel32.DeviceIoControl.return_value = success
    winapi.WinError.return_value = ctypes.WinError(32)  # ERROR_SHARING_VIOLATION
    assert plugin.ejectDevice(drive) is success
    winapi.windll.kernel32.CloseHandle.assert_called_once_with(42)
    winapi.windll.shell32.ShellExecuteExW.assert_not_called()
