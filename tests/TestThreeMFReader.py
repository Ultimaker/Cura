# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from importlib import import_module
from unittest.mock import MagicMock, patch
import zipfile

import pytest

from UM.Mesh.MeshFileHandler import MeshFileHandler
from UM.Scene.SceneNodeDecorator import SceneNodeDecorator

three_mf_reader = import_module("plugins.3MFReader.ThreeMFReader")  # A module name can't start with a digit in an import statement.


def _box(object_id, minimum, maximum):
    """Create a 3MF object with the shape of a box."""
    corners = [(x, y, z) for x in (minimum[0], maximum[0]) for y in (minimum[1], maximum[1]) for z in (minimum[2], maximum[2])]
    faces = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    vertices = "".join('<vertex x="{}" y="{}" z="{}"/>'.format(*corner) for corner in corners)
    triangles = "".join('<triangle v1="{}" v2="{}" v3="{}"/>'.format(*face) for face in faces)
    return '<object id="{}" type="model"><mesh><vertices>{}</vertices><triangles>{}</triangles></mesh></object>'.format(object_id, vertices, triangles)


def _assembly(object_id, *components):
    """Create a 3MF object that consists of other objects."""
    return '<object id="{}" type="model"><components>{}</components></object>'.format(object_id, "".join('<component objectid="{}"/>'.format(component) for component in components))


@pytest.fixture
def load(tmp_path):
    """Returns a function that loads a 3MF file like Cura does, and gives the nodes and their boxes in the coordinates of the printer."""

    def _load(objects, items):
        path = tmp_path / "test.3mf"
        model = '<model unit="millimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>{}</resources><build>{}</build></model>'
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("3D/3dmodel.model", model.format("".join(objects), "".join('<item objectid="{}" transform="{}"/>'.format(*item) for item in items)))

        application = MagicMock()
        application.getInstance.return_value = application
        application.getMultiBuildPlateModel().activeBuildPlate = 0
        application.getGlobalContainerStack().getProperty.return_value = 200  # Width and depth of the printer.
        with patch("cura.CuraApplication.CuraApplication.getInstance", return_value = application), \
             patch("UM.Application.Application.getInstance", return_value = application), \
             patch("cura.Scene.CuraSceneNode.SettingOverrideDecorator", SceneNodeDecorator), \
             patch.object(three_mf_reader, "ConvexHullDecorator", SceneNodeDecorator):
            nodes = MeshFileHandler.readerRead(MagicMock(), three_mf_reader.ThreeMFReader(), str(path))

        boxes = []
        for node in nodes:
            node._resetAABB()
            box = node.getBoundingBox()
            boxes.append([box.left, box.right, -box.front, -box.back, box.bottom, box.top])
        return nodes, boxes

    return _load


def test_objectInAssembly(load):
    """An assembly with one object, like 3D Builder makes them. The object must not move down along with the shift of the assembly."""
    nodes, boxes = load([_box(1, (0, 40, 0), (40, 80, 20)), _assembly(2, 1)], [(2, "1 0 0 0 1 0 0 0 1 -20 -60 0")])

    assert boxes[0] == pytest.approx([-20, 20, -20, 20, 0, 20])
    assert nodes[0].getParent() is None
    assert nodes[0].callDecoration("getZOffset") is None


@pytest.mark.parametrize("objects", [
    [_box(1, (0, 0, 0), (100, 60, 20)), _box(2, (0, 0, 0), (20, 20, 80))],
    [_box(3, (0, 0, 0), (100, 60, 20)), _box(4, (0, 0, 0), (20, 20, 80)), _assembly(1, 3), _assembly(2, 4)]
], ids = ["meshes", "assemblies"])
def test_centered(load, objects):
    """The models together end up in the middle of the build plate and keep their distance."""
    _, boxes = load(objects, [(1, "1 0 0 0 1 0 0 0 1 10 20 0"), (2, "1 0 0 0 1 0 0 0 1 130 20 0")])

    assert boxes[0] == pytest.approx([-70, 30, -30, 30, 0, 20])
    assert boxes[1] == pytest.approx([50, 70, -30, -10, 0, 80])


def test_centeredAssemblyOfSeveralObjects(load):
    _, boxes = load([_box(1, (0, 0, 0), (40, 40, 10)), _box(2, (60, 0, 0), (100, 60, 30)), _assembly(3, 1, 2)], [(3, "1 0 0 0 1 0 0 0 1 10 20 0")])

    assert boxes[0] == pytest.approx([-50, 50, -30, 30, 0, 30])


def test_scaledAndRotated(load):
    """The first model is half as large and the second one is turned by 90 degrees around the vertical axis."""
    _, boxes = load(
        [_box(1, (20, 40, 0), (60, 80, 40)), _box(2, (20, 40, 0), (60, 60, 40))],
        [(1, "0.5 0 0 0 0.5 0 0 0 0.5 0 0 0"), (2, "0 1 0 -1 0 0 0 0 1 100 0 0")])

    # In the file: x 10..30, y 20..40, z 0..20 and x 40..60, y 20..60, z 0..40.
    assert boxes[0] == pytest.approx([-25, -5, -20, 0, 0, 20])
    assert boxes[1] == pytest.approx([5, 25, -20, 20, 0, 40])


@pytest.mark.parametrize("bottom, top", [(-10, 0), (-10, 10), (-10, 50)])
def test_belowBuildPlate(load, bottom, top):
    """A model that reaches below the build plate stays there."""
    nodes, boxes = load([_box(1, (0, 0, bottom), (20, 20, top))], [(1, "1 0 0 0 1 0 0 0 1 0 0 0")])

    assert boxes[0] == pytest.approx([-10, 10, -10, 10, bottom, top])
    assert nodes[0].callDecoration("getZOffset") == pytest.approx(bottom)
