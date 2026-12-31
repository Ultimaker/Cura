# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock, patch

from cura.Machines.Models.GlobalStacksModel import GlobalStacksModel
from cura.PrinterOutput.PrinterOutputDevice import ConnectionType
from cura.Settings.CuraContainerRegistry import CuraContainerRegistry


def test_filterLocalOnly(container_registry):
    def printer(name, *connections):
        stack = MagicMock()
        stack.getName.return_value = name
        stack.configuredConnectionTypes = [connection.value for connection in connections]
        stack.getMetaDataEntry.side_effect = {}.get
        return stack

    container_registry.findContainerStacks.return_value = [
        printer("Local"),
        printer("USB", ConnectionType.UsbConnection),
        printer("Network", ConnectionType.NetworkConnection),
        printer("Cloud", ConnectionType.CloudConnection),
        printer("Mixed", ConnectionType.UsbConnection, ConnectionType.NetworkConnection)
    ]

    with patch.object(CuraContainerRegistry, "getInstance", return_value = container_registry):
        model = GlobalStacksModel()
        model._update()
        assert model.count == 5

        model.filterLocalOnly = True
        model._update()
        assert [item["name"] for item in model.items] == ["Local", "USB"]
