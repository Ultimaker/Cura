# Copyright (c) 2015 Ultimaker B.V.
# Copyright (c) 2013 David Braam
# Uranium is released under the terms of the LGPLv3 or higher.

from . import RemovableDrivePlugin
from .RemovableDriveOutputDevice import RemovableDriveOutputDevice

from UM.Logger import Logger

import glob
import os
import subprocess


class LinuxRemovableDrivePlugin(RemovableDrivePlugin.RemovableDrivePlugin):
    """Support for removable devices on Linux.

    TODO: This code uses the most basic interfaces for handling this.
    We should instead use UDisks2 to handle mount/unmount and hotplugging events.
    """

    def checkRemovableDrives(self):
        drives = {}
        for volume in glob.glob("/media/*"):
            if os.path.ismount(volume):
                drives[volume] = os.path.basename(volume)
            elif volume == "/media/"+os.getenv("USER"):
                for volume in glob.glob("/media/"+os.getenv("USER")+"/*"):
                    if os.path.ismount(volume):
                        drives[volume] = os.path.basename(volume)

        for volume in glob.glob("/run/media/" + os.getenv("USER") + "/*"):
            if os.path.ismount(volume):
                drives[volume] = os.path.basename(volume)

        return drives

    def performEjectDevice(self, device: RemovableDriveOutputDevice) -> bool:
        env = None
        if os.environ.get("APPDIR"):
            # The AppImage's umount can crash in the AppRun hooks when launching a system unmount helper.
            env = os.environ.copy()
            env["PATH"] = os.defpath
            env.pop("LD_LIBRARY_PATH", None)
            env.pop("LD_PRELOAD", None)

        with subprocess.Popen(
            ["umount", device.getId()],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env
        ) as process:
            output = process.communicate()

        Logger.log("d", "umount returned: %s.", repr(output))
        return process.returncode == 0
