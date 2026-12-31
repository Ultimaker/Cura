# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import os
from unittest.mock import patch

from plugins.RemovableDriveOutputDevice.LinuxRemovableDrivePlugin import LinuxRemovableDrivePlugin
from plugins.RemovableDriveOutputDevice.RemovableDriveOutputDevice import RemovableDriveOutputDevice


def test_ejectFromAppImage() -> None:
    with patch("UM.Application.Application.getInstance"):
        plugin = LinuxRemovableDrivePlugin()
        device = RemovableDriveOutputDevice("/media/user/SD card", "SD card")

    appimage_env = {
        "APPDIR": "/tmp/Cura.AppDir",
        "PATH": "/tmp/Cura.AppDir/bin" + os.pathsep + os.defpath,
        "LD_LIBRARY_PATH": "/tmp/Cura.AppDir/lib",
        "LD_PRELOAD": "libapprun_hooks.so"
    }
    with patch.dict(os.environ, appimage_env, clear=True), patch("subprocess.Popen") as popen:
        popen.return_value.__enter__.return_value.returncode = 0
        success = plugin.performEjectDevice(device)
        assert os.environ == appimage_env

    assert popen.call_args.args[0] == ["umount", "/media/user/SD card"]
    child_env = popen.call_args.kwargs.get("env")
    assert child_env is not None
    assert "/tmp/Cura.AppDir/bin" not in os.get_exec_path(child_env)
    assert "LD_LIBRARY_PATH" not in child_env
    assert "LD_PRELOAD" not in child_env
    assert success
