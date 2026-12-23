# Copyright (c) 2026 Ultimaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock

import pytest

from UM.Math.Polygon import Polygon
from cura.Arranging.Nest2DArrange import Nest2DArrange


def _node(left, right, bottom, top):
    node = MagicMock()
    node.callDecoration.return_value = Polygon([[left, bottom], [left, top], [right, top], [right, bottom]])
    return node


@pytest.mark.parametrize("left, right, width, fits", [
    (160, 180, 20, True),      # Completely outside the build plate.
    (-40, 160, 20, True),      # Crosses the edge, leaving room only on the left.
    (-140, 160, 20, False),    # The remaining strip is too narrow for the new model.
    (144, 160, 288.4, False),  # Even a 1 mm strip can block a nearly full-width model.
])
def test_fixedNodeBeyondEdge(left, right, width, fits):
    volume = MagicMock()
    volume.getWidth.return_value = 300
    volume.getDepth.return_value = 200
    volume.getEdgeDisallowedSize.return_value = 5
    volume.getDisallowedAreas.return_value = []
    fixed = _node(left, right, -90, 90)
    new = _node(-width / 2, width / 2, -10, 10)
    factor = 1000

    arranger = Nest2DArrange([new], volume, [fixed], factor = factor)
    success, items = arranger.findNodePlacement()

    assert success == fits
    assert len(items) == 1
    assert (items[0].binId() == 0) == fits
    if fits:
        # The new model must fit to the left of the occupied area on the plate.
        x = items[0].translation().x() / factor
        assert -145 <= x - width / 2
        assert x + width / 2 <= min(left, 145)
