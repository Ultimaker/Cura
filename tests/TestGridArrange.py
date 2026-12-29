# Copyright (c) 2025 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock
import numpy

from UM.Math.AxisAlignedBox import AxisAlignedBox
from UM.Math.Polygon import Polygon
from UM.Math.Vector import Vector
from cura.Arranging.GridArrange import GridArrange


def test_grid_arrange_respects_fixed_nodes_disallowed_areas_and_elliptic_plate():
    build_volume = MagicMock()
    build_volume.getBoundingBox.return_value = AxisAlignedBox(
        minimum=Vector(-100, 0, -100),
        maximum=Vector(100, 200, 100),
    )
    build_volume.getEdgeDisallowedSize.return_value = 2.0
    build_volume.getShape.return_value = "elliptic"
    build_volume.getDisallowedAreas.return_value = [
        Polygon(numpy.array([[-100, -100], [-85, -100], [-85, 100], [-100, 100]], dtype=numpy.float32)),
    ]

    fixed_node = MagicMock()
    fixed_node.getBoundingBox.return_value = AxisAlignedBox(
        minimum=Vector(-10, 0, -10),
        maximum=Vector(10, 10, 10),
    )

    nodes_to_arrange = []
    for _ in range(5):
        n = MagicMock()
        n.getBoundingBox.return_value = AxisAlignedBox(minimum=Vector(0, 0, 0), maximum=Vector(15, 10, 15))
        nodes_to_arrange.append(n)

    arranger = GridArrange(nodes_to_arrange, build_volume, [fixed_node])

    assert len(arranger._fixed_nodes_grid_ids) > 0
    assert arranger._allowed_grid_idx.isdisjoint(arranger._fixed_nodes_grid_ids)
    assert len(arranger._allowed_grid_idx) > 0
    # Every allowed grid cell must lie inside the elliptic disc
    for gx, gy in arranger._allowed_grid_idx:
        assert arranger._checkGridUnderDiscSpace(gx, gy)
