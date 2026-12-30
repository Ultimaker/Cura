# Cura is released under the terms of the LGPLv3 or higher.

import plistlib
from unittest.mock import patch

import pytest
from serial.tools.list_ports_common import ListPortInfo

from UM.Platform import Platform
from plugins.USBPrinting.USBPrinterOutputDeviceManager import USBPrinterOutputDeviceManager


@pytest.fixture
def manager(application, monkeypatch):
    for key in ("CURA_DEVICENAMES", "CURA_DEVICETYPES", "CURA_DEVICEINFOS"):
        monkeypatch.delenv(key, raising = False)
    with patch("UM.Application.Application.getInstance", return_value = application), \
            patch.object(USBPrinterOutputDeviceManager, "_USBPrinterOutputDeviceManager__instance", None):
        yield USBPrinterOutputDeviceManager(application)


def test_mac_skips_bluetooth_ports_without_requiring_usb_metadata(manager):
    incoming = "/dev/cu.Bluetooth-Incoming-Port"
    headset = "/dev/cu.GalaxyBudsPro24A5"
    printer = "/dev/cu.usbserial-210"
    ports = [ListPortInfo(device) for device in (incoming, headset, printer)]
    registry = plistlib.dumps([
        {"IOObjectClass": "IOBluetoothDevice", "IORegistryEntryChildren": {
            "IORegistryEntryName": "IOUserPseudoSerial", "IORegistryEntryChildren": {"IOCalloutDevice": incoming}}},
        {"IOObjectClass": "IOBluetoothSerialClient", "IORegistryEntryChildren": {"IOCalloutDevice": headset}},
        {"IOObjectClass": "IOUSBHostDevice", "IORegistryEntryChildren": {"IOCalloutDevice": printer}}
    ])
    with patch.object(Platform, "isOSX", return_value = True), \
            patch("serial.tools.list_ports.comports", return_value = ports), \
            patch("subprocess.check_output", return_value = registry):
        assert manager.getSerialPortList() == [printer]


@pytest.mark.parametrize("only_usb", [False, True])
def test_other_platforms_keep_existing_port_selection(manager, only_usb):
    ports = [("COM1", "Serial", "n/a"), ("COM2", "Printer", "USB VID:PID=1234:5678")]
    with patch.object(Platform, "isOSX", return_value = False), \
            patch("serial.tools.list_ports.comports", return_value = ports), \
            patch("subprocess.check_output") as query:
        assert manager.getSerialPortList(only_list_usb = only_usb) == (["COM2"] if only_usb else ["COM1", "COM2"])
        query.assert_not_called()


def test_mac_registry_failure_defers_new_ports_until_next_scan(manager):
    printer = "/dev/cu.usbserial-210"
    manager._serial_port_list = [printer]
    ports = [ListPortInfo(printer), ListPortInfo("/dev/cu.Headphones")]
    with patch.object(Platform, "isOSX", return_value = True), \
            patch("serial.tools.list_ports.comports", return_value = ports), \
            patch("subprocess.check_output", side_effect = OSError):
        assert manager.getSerialPortList() == [printer]
