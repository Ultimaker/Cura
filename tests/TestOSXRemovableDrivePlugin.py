# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import plistlib
import subprocess
from unittest.mock import patch

import pytest

from UM.Application import Application
from plugins.RemovableDriveOutputDevice.OSXRemovableDrivePlugin import OSXRemovableDrivePlugin


@pytest.fixture()
def plugin(application):
    with patch.object(Application, "getInstance", return_value = application):
        return OSXRemovableDrivePlugin()


def test_legacyUSBReport(plugin):
    usb = [{"_items": [{"Media": [{"removable_media": "yes", "volumes": [{"mount_point": "/Volumes/USB"}]}]}]}]
    with patch("subprocess.check_output", side_effect = [plistlib.dumps(usb), plistlib.dumps([])]):
        assert plugin.checkRemovableDrives() == {"/Volumes/USB": "USB"}


def test_emptyUSBReport(plugin):
    card = {"removable_media": "yes", "volumes": [{"mount_point": "/Volumes/SD", "_name": "Camera"}]}
    disks = [
        {"DeviceIdentifier": "disk4", "Partitions": [
            {"DeviceIdentifier": "disk4s1"},
            {"DeviceIdentifier": "disk4s2", "MountPoint": "/Volumes/USB 1"}
        ]},
        {"DeviceIdentifier": "disk5", "MountPoint": "/Volumes/Stick"}
    ]

    def readPlist(command, **kwargs):
        reports = {
            ("system_profiler", "SPUSBDataType", "-xml"): [{"_dataType": "SPUSBDataType"}],
            ("system_profiler", "SPCardReaderDataType", "-xml"): [{"_items": [card]}],
            ("diskutil", "list", "-plist", "external", "physical"): {"AllDisksAndPartitions": disks},
            ("diskutil", "info", "-plist", "disk4s2"): {"BusProtocol": "USB", "RemovableMedia": True,
                                                       "WritableVolume": True, "MountPoint": "/Volumes/USB 1",
                                                       "VolumeName": "USB"},
            ("diskutil", "info", "-plist", "disk5"): {"BusProtocol": "USB", "RemovableMedia": True,
                                                     "WritableVolume": True, "MountPoint": "/Volumes/Stick"}
        }
        return plistlib.dumps(reports[tuple(command)])

    with patch("subprocess.check_output", side_effect = readPlist):
        assert plugin.checkRemovableDrives() == {"/Volumes/USB 1": "USB", "/Volumes/Stick": "Stick",
                                                "/Volumes/SD": "Camera"}


@pytest.mark.parametrize("overrides", [
    {"RemovableMedia": False}, {"BusProtocol": "Thunderbolt"}, {"MountPoint": ""}, {"WritableVolume": False}
])
def test_excludeUnsuitableVolumes(plugin, overrides):
    volume = {"DeviceIdentifier": "disk4", "MountPoint": "/Volumes/Drive"}
    info = {**volume, "BusProtocol": "USB", "RemovableMedia": True, "WritableVolume": True, **overrides}
    reports = [[], [], {"AllDisksAndPartitions": [volume]}, info]
    with patch("subprocess.check_output", side_effect = [plistlib.dumps(report) for report in reports]):
        assert plugin.checkRemovableDrives() == {}


def test_disconnectedUSBDoesNotHideCard(plugin):
    card = {"removable_media": "yes", "volumes": [{"mount_point": "/Volumes/SD"}]}
    disk = {"DeviceIdentifier": "disk4", "MountPoint": "/Volumes/USB"}
    responses = [plistlib.dumps([]), plistlib.dumps([{"_items": [card]}]),
                 plistlib.dumps({"AllDisksAndPartitions": [disk]}), subprocess.CalledProcessError(1, "diskutil")]
    with patch("subprocess.check_output", side_effect = responses):
        assert plugin.checkRemovableDrives() == {"/Volumes/SD": "SD"}
