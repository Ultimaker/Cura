# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock, patch

import pytest

from cura.Machines.Models.GenericMaterialsModel import GenericMaterialsModel
from cura.Machines.Models.MaterialBrandsModel import MaterialBrandsModel


class ManualTimer:
    """Stands in for the single-shot QTimer of the lists, since that needs a running Qt application."""

    def __init__(self, parent):
        self.timeout = MagicMock()
        self.setInterval = self.setSingleShot = MagicMock()
        self._active = False

    def start(self):
        self._active = True

    def isActive(self):
        return self._active

    def fire(self):
        self._active = False  # Like QTimer, no longer active by the time it signals the timeout.
        self.timeout.connect.call_args.args[0]()


@pytest.fixture()
def material_lists(application):
    global_stack = MagicMock(extruderList = [MagicMock()])
    application.getMachineManager().activeMachine = global_stack
    application.getGlobalContainerStack.return_value = global_stack
    with patch("cura.CuraApplication.CuraApplication.getInstance", return_value = application), \
            patch("cura.Machines.Models.BaseMaterialsModel.ContainerTree"), \
            patch("cura.Machines.Models.BaseMaterialsModel.QTimer", ManualTimer):
        yield [GenericMaterialsModel(), MaterialBrandsModel()]


@pytest.mark.parametrize("first, last", [(0, 1), (1, 0)])
def test_isUpdatePendingWhenListsRefresh(material_lists, first, last):
    """The material manager restores its selection once no list is pending, so only the last refresh may report that.

    See https://github.com/Ultimaker/Cura/issues/12285.
    """
    is_pending = [model.isUpdatePending for model in material_lists]
    pending_at_refresh = []
    for model in material_lists:
        model.itemsChanged.connect(lambda: pending_at_refresh.append(any(pending() for pending in is_pending)))
        model._onChanged()

    material_lists[first]._update_timer.fire()
    material_lists[last]._update_timer.fire()

    assert pending_at_refresh == [True, False]
