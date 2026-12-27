# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import math
from unittest.mock import MagicMock, patch

import numpy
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
        instance.return_value.getPreferences.return_value.getValue.return_value = False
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


def test_centerSuccessfulArrangement(plate):
    root = SceneNode()
    nodes = [model(root, 85, 85, x) for x in (0, 200)]
    nodes[1].setPosition(Vector(200, 7, 0))
    operation, rejected = Nest2DArrange(nodes, plate, factor = 1000).createGroupOperationForArrange()
    assert rejected == 0
    operation.redo()
    a, b = [node.getPosition() for node in nodes]
    assert a.x + b.x == pytest.approx(0, abs = 0.01)
    assert a.z + b.z == pytest.approx(0, abs = 0.01)
    assert (a.y, b.y) == (1, 7)
    assert math.hypot(a.x - b.x, a.z - b.z) == pytest.approx(86.5, abs = 0.01)


def test_centeringDoesNotCrossExclusion(plate):
    root = SceneNode()
    nodes = [model(root, 85, 85, x) for x in (0, 200)]
    exclusion = Polygon([[60, -150], [150, -150], [150, 150], [60, 150]])
    plate.getDisallowedAreas.return_value = [exclusion]
    operation, rejected = Nest2DArrange(nodes, plate).createGroupOperationForArrange()
    assert rejected == 0
    operation.redo()
    assert all(not node.callDecoration("getConvexHull").intersectsPolygon(exclusion) for node in nodes)


@pytest.mark.parametrize("width, depth, thickness, legs", [(220, 230, 55, 2), (280, 240, 50, 1)])
def test_interlockConcaveParts(plate, width, depth, thickness, legs):
    # U and L shapes only fit by sliding the legs past each other.
    plate.getEdgeDisallowedSize.return_value = 0.625
    root = SceneNode()
    mesh = MeshBuilder()
    mesh.addCube(width, 2, thickness, Vector(0, 0, (thickness - depth) / 2))
    for side in (-1, 1)[:legs]:
        x = side * (width - thickness) / 2
        mesh.addCube(thickness, 2, depth - thickness, Vector(x, 0, thickness / 2))
    data = mesh.build()
    nodes = [model(root, width, depth, x) for x in (0, 200)]
    for node in nodes:
        node.setMeshData(data)

    assert not Nest2DArrange(nodes, plate, lock_rotation = True).findNodePlacement()[0]
    operation, rejected = Nest2DArrange(nodes, plate, factor = 1000).createGroupOperationForArrange()
    assert rejected == 0
    operation.redo()
    first, second = [node.callDecoration("getConvexHull") for node in nodes]
    assert first.intersectsPolygon(second)

    # Check the solid bars independently of the outline used for packing.
    bars = []
    for node in nodes:
        vertices = data.getTransformed(node.getWorldTransformation()).getVertices()[:, [0, 2]]
        assert (abs(vertices) <= 149).all()
        bars.append([(part.min(axis = 0), part.max(axis = 0)) for part in numpy.split(vertices, legs + 1)])
    for low, high in bars[0]:
        for other_low, other_high in bars[1]:
            assert numpy.maximum(low - other_high, other_low - high).max() >= 1.5
    operation.undo()
    assert [node.getPosition().x for node in nodes] == pytest.approx([0, 200])

    # Interlocking would lose the required clearance of an expanded hull.
    decorator = nodes[0].getDecorator(ConvexHullDecorator)
    decorator._getSettingProperty = lambda key, prop: 1 if key == "xy_offset" else 0
    assert not Nest2DArrange(nodes, plate).findNodePlacement()[0]
