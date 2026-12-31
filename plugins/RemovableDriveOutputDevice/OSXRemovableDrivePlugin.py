# Copyright (c) 2015 Ultimaker B.V.
# Copyright (c) 2013 David Braam
# Uranium is released under the terms of the LGPLv3 or higher.

from . import RemovableDrivePlugin

import subprocess
import os

import plistlib
from xml.parsers.expat import ExpatError


class OSXRemovableDrivePlugin(RemovableDrivePlugin.RemovableDrivePlugin):
    """Support for removable devices on Mac OSX"""

    def checkRemovableDrives(self):
        usb = self._readPlist(["system_profiler", "SPUSBDataType", "-xml"]) or []
        cards = self._readPlist(["system_profiler", "SPCardReaderDataType", "-xml"]) or []

        # On macOS Tahoe and later the legacy USB report succeeds without returning any items.
        drives = {} if any(report.get("_items") for report in usb) else self._getUSBVolumes()
        result = self._recursiveSearch(usb + cards, "removable_media")

        for drive in result:
            # Ignore everything not explicitly marked as removable
            if drive["removable_media"] != "yes":
                continue

            # Ignore any removable device that does not have an actual volume
            if "volumes" not in drive or not drive["volumes"]:
                continue

            for volume in drive["volumes"]:
                if not "mount_point" in volume:
                    continue

                mount_point = volume["mount_point"]

                if "_name" in volume:
                    drive_name = volume["_name"]
                else:
                    drive_name = os.path.basename(mount_point)

                drives[mount_point] = drive_name

        return drives

    def performEjectDevice(self, device):
        p = subprocess.Popen(["diskutil", "eject", device.getId()], stdin = subprocess.PIPE, stdout = subprocess.PIPE, stderr = subprocess.PIPE)
        p.communicate()

        return_code = p.wait()
        if return_code != 0:
            return False
        else:
            return True

    def _getUSBVolumes(self):
        drives = {}
        disks = self._readPlist(["diskutil", "list", "-plist", "external", "physical"]) or {}
        for disk in disks.get("AllDisksAndPartitions", []):
            # A USB stick can have a filesystem directly on the disk or on a partition.
            for volume in [disk, *disk.get("Partitions", [])]:
                if not volume.get("MountPoint"):
                    continue

                info = self._readPlist(["diskutil", "info", "-plist", volume["DeviceIdentifier"]])
                if not info or info.get("BusProtocol") != "USB" or not info.get("RemovableMedia"):
                    continue

                mount_point = info.get("MountPoint")
                if mount_point and info.get("WritableVolume"):
                    drives[mount_point] = info.get("VolumeName") or os.path.basename(mount_point)

        return drives

    @staticmethod
    def _readPlist(command):
        try:
            return plistlib.loads(subprocess.check_output(command, stderr = subprocess.DEVNULL, timeout = 5))
        except (OSError, subprocess.SubprocessError, plistlib.InvalidFileException, ExpatError):
            # A drive can disappear between listing the disks and querying the volume.
            return None

    # Recursively search for key in a plist parsed by plistlib
    def _recursiveSearch(self, plist, key):
        result = []
        for entry in plist:
            if key in entry:
                result.append(entry)
                continue

            if "_items" in entry:
                result.extend(self._recursiveSearch(entry["_items"], key))

            if "Media" in entry:
                result.extend(self._recursiveSearch(entry["Media"], key))

        return result
