# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import math
from unittest.mock import MagicMock, patch

import pytest

from UM.Math.Polygon import Polygon
from UM.Math.Quaternion import Quaternion
from UM.Math.Vector import Vector
from UM.Mesh.MeshBuilder import MeshBuilder
from UM.Scene.SceneNode import SceneNode
from cura.Arranging.Nest2DArrange import Nest2DArrange
from cura.Scene.ConvexHullDecorator import ConvexHullDecorator


@pytest.fixture
def plate():
    with patch("UM.Application.Application.getInstance") as instance, patch("cura.Settings.ExtruderManager.ExtruderManager.getInstance"):
        stack = instance.return_value.getGlobalContainerStack.return_value
        stack.getProperty.side_effect = lambda key, prop: {
            "print_sequence": "all_at_once",
            "material_shrinkage_percentage_xy": 100,
        }.get(key)
        volume = MagicMock()
        volume.getWidth.return_value = volume.getDepth.return_value = 300
        volume.getEdgeDisallowedSize.return_value = 1
        volume.getDisallowedAreas.return_value = []
        yield volume


def model(root, width, depth, x, angle = 0):
    mesh = MeshBuilder()
    mesh.addCube(width, 2, depth)
    node = SceneNode(root)
    node.setMeshData(mesh.build())
    node.rotate(Quaternion.fromAngleAxis(math.radians(angle), Vector(0, -1, 0)))
    node.setPosition(Vector(x, 1, 0))
    decorator = ConvexHullDecorator()
    decorator._getSettingProperty = lambda key, prop: 0
    node.addDecorator(decorator)
    return node


@pytest.mark.parametrize("count, width, depth, angle", [(4, 125, 125, 0), (5, 235, 48, 30)])
def test_arrangeAllOnFreePlate(plate, count, width, depth, angle):
    # Placing the first copy at the center leaves too little room on either side.
    root = SceneNode()
    nodes = [model(root, width, depth, 50 * i, angle) for i in range(count)]
    if angle:
        assert not Nest2DArrange(nodes, plate, lock_rotation = True).findNodePlacement()[0]

    operation, rejected = Nest2DArrange(nodes, plate, factor = 1000).createGroupOperationForArrange()
    assert rejected == 0
    operation.redo()
    areas = [node.callDecoration("getConvexHull") for node in nodes]
    for i, area in enumerate(areas):
        assert (abs(area.getPoints()) <= 149).all()
        assert not any(area.intersectsPolygon(other) for other in areas[:i])
    bounds = Polygon.getGlobalBoundingBox(areas)
    assert bounds.left == pytest.approx(-bounds.right, abs = 0.1)
    assert bounds.top == pytest.approx(-bounds.bottom, abs = 0.1)
    operation.undo()
    assert [node.getPosition().x for node in nodes] == pytest.approx([50 * i for i in range(count)])


@pytest.mark.parametrize("fixed_model", [False, True])
def test_arrangeAllKeepsObstaclesInPlace(plate, fixed_model):
    root = SceneNode()
    nodes = [model(root, 125, 125, 0) for _ in range(4)]
    obstacle = model(root, 70, 70, 0)
    if not fixed_model:
        plate.getDisallowedAreas.return_value = [obstacle.callDecoration("getConvexHull")]
    success, _ = Nest2DArrange(nodes, plate, [obstacle] if fixed_model else []).findNodePlacement()
    assert not success


def test_arrangeAllDoesNotAcceptPartialBin(plate):
    # libnest2d can report one bin even though it skipped the oversized part.
    root = SceneNode()
    nodes = [model(root, width, 125, 0) for width in (125, 320, 125)]
    success, items = Nest2DArrange(nodes, plate).findNodePlacement()
    assert not success
    assert any(item.binId() != 0 for item in items)


def test_arrangeAllRespectsNarrowNozzleExclusion(plate):
    # The nester clips obstacles 1 mm inside the usable plate. The right nozzle
    # cannot reach this last fraction of a millimetre either.
    root = SceneNode()
    nodes = [model(root, 147.4, 147.4, 0) for _ in range(4)]
    plate.getDisallowedAreas.return_value = [Polygon([[148.05, -150], [150, -150], [150, 150], [148.05, 150]])]
    assert not Nest2DArrange(nodes, plate, factor = 1000).findNodePlacement()[0]

    # The standard 1 mm border is already accounted for in the usable width.
    plate.getDisallowedAreas.return_value = [Polygon([[149, -150], [150, -150], [150, 150], [149, 150]])]
    assert Nest2DArrange(nodes, plate, factor = 1000).findNodePlacement()[0]
