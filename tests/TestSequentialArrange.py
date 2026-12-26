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
from cura.Scene.ConvexHullDecorator import ConvexHullDecorator
from cura.Arranging.Nest2DArrange import Nest2DArrange


@pytest.fixture
def application():
    with patch("UM.Application.Application.getInstance") as instance, patch("cura.Settings.ExtruderManager.ExtruderManager.getInstance"):
        app = instance.return_value
        app.getPreferences.return_value.getValue.return_value = False
        app.getGlobalContainerStack.return_value.getProperty.side_effect = lambda key, prop: {
            ("print_sequence", "value"): "one_at_a_time",
            ("print_sequence", "enabled"): True,
            ("adhesion_type", "value"): "none",
            ("material_shrinkage_percentage_xy", "value"): 100,
        }.get((key, prop))
        yield app


def rectangle(left, bottom, right, top):
    return Polygon([[left, bottom], [left, top], [right, top], [right, bottom]])


def model(area, head, offset = 0):
    node = SceneNode()
    decorator = ConvexHullDecorator()
    decorator._compute2DConvexHull = MagicMock(return_value = area)
    decorator._global_stack.getHeadAndFansCoordinates.return_value = head.getPoints()
    decorator._getSettingProperty = lambda key, prop: offset if key == "machine_nozzle_offset_x" else 0
    node.addDecorator(decorator)
    return node


def volume(width, depth, disallowed = None):
    plate = MagicMock()
    plate.getWidth.return_value = width
    plate.getDepth.return_value = depth
    plate.getEdgeDisallowedSize.return_value = 0
    plate.getDisallowedAreas.return_value = disallowed or []
    return plate


def placedArea(area, item):
    assert item.binId() == 0
    assert item.rotation() == 0
    return area.translate(item.translation().x() / 1000, item.translation().y() / 1000)


def copies(count, width, depth, angle = 0):
    mesh = MeshBuilder()
    mesh.addCube(width, 20, depth)
    data = mesh.build()
    root = SceneNode()
    head = rectangle(-26, -32, 32, 34)
    nodes = []
    for i in range(count):
        node = SceneNode(root)
        node.setMeshData(data)
        node.rotate(Quaternion.fromAngleAxis(math.radians(angle), Vector(0, -1, 0)))
        node.setPosition(Vector(15 * i, 10, -5 * i))
        decorator = ConvexHullDecorator()
        decorator._global_stack.getHeadAndFansCoordinates.return_value = head.getPoints()
        decorator._getSettingProperty = lambda key, prop: 0
        node.addDecorator(decorator)
        nodes.append(node)
    return nodes


@pytest.mark.parametrize("side, size", [(2, 42.4), (3, 20)])
def test_sequentialCopiesFormCenteredRows(application, side, size):
    # Exercise both the clearance retry and a layout that already fits the original search.
    nodes = copies(side ** 2, size, size)
    operation, rejected = Nest2DArrange(nodes, volume(300, 300), factor = 1000).createGroupOperationForArrange()
    assert rejected == 0
    operation.redo()
    positions = {(round(node.getPosition().x, 2), round(node.getPosition().z, 2)) for node in nodes}
    xs = sorted({x for x, z in positions})
    zs = sorted({z for x, z in positions})
    assert len(xs) == len(zs) == side
    assert positions == {(x, z) for x in xs for z in zs}
    for axis in (xs, zs):
        assert axis == pytest.approx([-value for value in reversed(axis)])
    # Cross each row once, without a diagonal return to the far side.
    for first, second in zip(nodes, nodes[1:]):
        assert (second.getPosition() - first.getPosition()).length() <= size + 34 + 1.51
    for node in nodes:
        for other in nodes:
            if node is not other:
                assert not node.callDecoration("getPrintingArea").intersectsPolygon(other.callDecoration("getConvexHullHeadFull"))
    operation.undo()
    assert [node.getPosition().x for node in nodes] == pytest.approx([15 * i for i in range(side ** 2)])


def test_sequentialCopiesTravelAcrossShortSide(application):
    # Like #4192, these copies fit closer together across their long sloping edges.
    nodes = copies(3, 90, 20, 30)
    operation, rejected = Nest2DArrange(nodes, volume(300, 300), lock_rotation = True).createGroupOperationForArrange()
    assert rejected == 0
    operation.redo()
    first, middle, last = [node.getPosition() for node in reversed(nodes)]
    assert first.x < middle.x < last.x and first.z > middle.z > last.z
    first_move = (middle - first).length()
    second_move = (last - middle).length()
    assert first_move == pytest.approx(second_move, abs = 0.1)
    # 20 mm print, at most the head's corner radius and 1.5 mm gap per move.
    assert first_move + second_move <= 2 * (20 + math.hypot(32, 34) + 1.6)
    for node in nodes:
        assert node.callDecoration("getPrintingArea").getBoundingBox().width == pytest.approx(87.9, abs = 0.1)
        for other in nodes:
            if node is not other:
                assert not node.callDecoration("getPrintingArea").intersectsPolygon(other.callDecoration("getConvexHullHeadFull"))


def test_sequentialCopiesKeepValidPlacementWhenRowIsBlocked(application):
    # The centered pair would put the right print into the excluded strip.
    # There is still room to place the copies along the depth of the plate.
    area = rectangle(-10, -10, 10, 10)
    head = rectangle(-3, -10, 3, 10)
    excluded = rectangle(20, -75, 25, 75)
    mesh = MeshBuilder()
    mesh.addCube(20, 20, 20)
    data = mesh.build()
    nodes = [model(area, head), model(area, head)]
    for node in nodes:
        node.setMeshData(data)
    plate = volume(50, 150, [excluded])
    success, items = Nest2DArrange(nodes, plate, factor = 1000, lock_rotation = True).findNodePlacement()
    assert success
    first, second = [placedArea(area, item) for item in items]
    assert not first.intersectsPolygon(excluded)
    assert not second.intersectsPolygon(excluded)
    assert not first.intersectsPolygon(second.getMinkowskiHull(head))


def test_sequentialArrange(application):
    # CR-10 head and the three printing areas (including skirts) from #4192.
    head = rectangle(-26, -32, 32, 34)
    areas = [rectangle(-40.4, -56, 40.4, 56), rectangle(159, -108.4, 271, -27.6), rectangle(159, 27.6, 271, 108.4)]
    nodes = [model(area, head) for area in areas]
    arranger = Nest2DArrange(nodes, volume(300, 300), factor = 1000)
    success, items = arranger.findNodePlacement()

    assert success
    assert len(items) == len(areas)
    placed = [placedArea(area, item) for area, item in zip(areas, items)]
    for area in placed:
        for other in placed:
            if other is not area:
                assert not area.intersectsPolygon(other.getMinkowskiHull(head))

    # Automatic push-free would move these parts off the plate again.
    application.getPreferences.return_value.getValue.return_value = True
    assert not arranger.findNodePlacement()[0]


def test_sequentialArrangeAtPlateEdges(application):
    # The parts need 100 + 72 mm, 10 mm of head clearance and 1.5 mm spacing.
    # They fit in 190 mm only if the head can overhang the edges.
    head = rectangle(-10, -10, 10, 10)
    areas = [rectangle(-50, -30, 50, 30), rectangle(-36, -30, 36, 30)]
    plate = volume(200, 100)
    plate.getEdgeDisallowedSize.return_value = 5
    arranger = Nest2DArrange([model(area, head) for area in areas], plate, factor = 1000)
    success, items = arranger.findNodePlacement()

    assert success
    first, second = [placedArea(area, item) for area, item in zip(areas, items)]
    assert not first.intersectsPolygon(second.getMinkowskiHull(head))
    for area in (first, second):
        assert (abs(area.getPoints()) <= [95, 45]).all()

    # Narrowing the usable width to 180 mm must still prevent placement.
    plate.getEdgeDisallowedSize.return_value = 10
    assert not arranger.findNodePlacement()[0]


@pytest.mark.parametrize("horizontal", [False, True])
def test_sequentialArrangeAlignsLongEdges(application, horizontal):
    # The two narrow parts need different turns. Rotating the head along with
    # the parts would give the wrong clearance across the short side.
    width, depth = (85, 35) if horizontal else (35, 85)
    head = rectangle(-25, -10, 25, 10) if horizontal else rectangle(-10, -25, 10, 25)
    root = SceneNode()
    nodes = []
    for angle, x in [(30, 65), (-15, -35)]:
        mesh = MeshBuilder()
        mesh.addCube(80, 2, 10)
        node = SceneNode(root)
        node.setMeshData(mesh.build())
        node.rotate(Quaternion.fromAngleAxis(math.radians(angle), Vector(0, -1, 0)))
        node.setPosition(Vector(x, 1, 20))
        decorator = ConvexHullDecorator()
        decorator._global_stack.getHeadAndFansCoordinates.return_value = head.getPoints()
        decorator._getSettingProperty = lambda key, prop: 0
        node.addDecorator(decorator)
        nodes.append(node)

    plate = volume(width, depth)
    assert not Nest2DArrange(nodes, plate, lock_rotation = True).findNodePlacement()[0]
    operation, rejected = Nest2DArrange(nodes, plate).createGroupOperationForArrange()
    assert rejected == 0
    operation.redo()
    for node in nodes:
        area = node.callDecoration("getPrintingArea")
        assert (abs(area.getPoints()) <= [width / 2, depth / 2]).all()
        assert area.getBoundingBox().width == pytest.approx(80 if horizontal else 10)
    assert not nodes[0].callDecoration("getPrintingArea").intersectsPolygon(nodes[1].callDecoration("getConvexHullHeadFull"))
    operation.undo()
    assert [node.getPosition().x for node in nodes] == pytest.approx([65, -35])

    # The selected nozzle cannot reach the last 10 mm of the plate.
    plate.getDisallowedAreas.return_value = [rectangle(width / 2 - 10, -50, width / 2, 50)]
    _, rejected = Nest2DArrange(nodes, plate).createGroupOperationForArrange()
    assert rejected == len(nodes)


@pytest.mark.parametrize("offset", [0, 48])
def test_sequentialArrangeRespectsNozzleRange(application, offset):
    # A fixed part in the centre leaves room on just one side for each nozzle.
    head = rectangle(-22, -38, 70, 38)
    area = rectangle(-8, -10, 8, 10)
    left = rectangle(-136, -55, -88, 55)
    right = rectangle(88, -55, 136, 55)
    excluded = left if offset else right
    plate = volume(272, 110, [excluded])
    arranger = Nest2DArrange([model(area, head, offset)], plate, [model(area, head, offset)], factor = 1000, lock_rotation = True)
    success, items = arranger.findNodePlacement()

    assert success
    placed = placedArea(area, items[0])
    head = head.translate(-offset, 0)
    assert not placed.intersectsPolygon(excluded)
    assert not placed.intersectsPolygon(area.getMinkowskiHull(head))
    assert not area.intersectsPolygon(placed.getMinkowskiHull(head))

    # No location remains when both edges are unavailable.
    plate.getDisallowedAreas.return_value = [left, right]
    assert not arranger.findNodePlacement()[0]
