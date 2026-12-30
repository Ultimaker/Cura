# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from copy import deepcopy
from importlib import import_module
from unittest.mock import MagicMock, patch

import pytest

from UM.Math.Quaternion import Quaternion
from UM.Math.Vector import Vector
from UM.Mesh.MeshBuilder import MeshBuilder
from UM.Scene.GroupDecorator import GroupDecorator
from UM.Scene.SceneNodeDecorator import SceneNodeDecorator
from cura.CuraApplication import CuraApplication
from cura.Scene.BuildPlateDecorator import BuildPlateDecorator
from cura.Scene.CuraSceneNode import CuraSceneNode
from cura.Scene.ZOffsetDecorator import ZOffsetDecorator


class EmptyDecorator(SceneNodeDecorator):
    def __deepcopy__(self, memo):
        return EmptyDecorator()


@pytest.fixture
def application():
    """An application with a scene that models can be loaded in."""
    application = MagicMock()
    application.getInstance.return_value = application
    application.getController().getScene().getRoot.return_value = CuraSceneNode(no_setting_override = True)
    application.getOperationStack().push = lambda operation: operation.redo()
    application.getMultiBuildPlateModel().activeBuildPlate = 0
    application._non_sliceable_extensions = []
    application._read_operation_is_project_file = False
    with patch("cura.CuraApplication.CuraApplication.getInstance", return_value = application), \
         patch("UM.Application.Application.getInstance", return_value = application), \
         patch("cura.Scene.CuraSceneNode.SettingOverrideDecorator", EmptyDecorator), \
         patch("cura.CuraApplication.ConvexHullDecorator", EmptyDecorator), \
         patch("cura.CuraApplication.Nest2DArrange"):
        yield application


def _node():
    node = CuraSceneNode()
    node.addDecorator(BuildPlateDecorator(0))
    node.setSelectable(True)
    return node


def _box(x, z, bottom = 0, height = 10):
    """Create a model with the shape of a box, at a horizontal position and a height above the build plate."""
    builder = MeshBuilder()
    builder.addCube(10, height, 10)
    node = _node()
    node.setMeshData(builder.build())
    node.setPosition(Vector(x, bottom + height / 2, z))
    return node


def _group(*nodes):
    group = _node()
    group.addDecorator(GroupDecorator())
    for node in nodes:
        node.setParent(group)
    return group


def _load(application, file_name, *nodes):
    job = MagicMock()
    job.getResult.return_value = nodes
    job.getFileName.return_value = file_name
    CuraApplication._readMeshFinished(application, job)


def _loadProject(application, file_name, *nodes):
    reader = MagicMock()
    reader._3mf_mesh_reader.read.return_value = nodes
    workspace_reader = import_module("plugins.3MFReader.ThreeMFWorkspaceReader")  # A module name can't start with a digit in an import statement.
    workspace_reader.ThreeMFWorkspaceReader._loadAndAddNodesToScene(reader, file_name, False)


def _place(node):
    """The horizontal position of a node, and the height of its lowest point."""
    position = node.getWorldPosition()
    return round(position.x, 3), round(position.z, 3), round(node.getBoundingBox().bottom, 3)


@pytest.mark.parametrize("load", [_load, _loadProject])
def test_backToPositionInFile(application, load):
    nodes = [_box(20, -30), _box(-40, 10, bottom = 25), _box(50, 60, bottom = -4)]
    load(application, "test.3mf", *nodes)
    for node in nodes:
        node.translate(Vector(7, 8, 9))

    CuraApplication.resetAllTranslation(application)

    assert [_place(node) for node in nodes] == [(20, -30, 0), (-40, 10, 25), (50, 60, -4)]
    # Without this, a model that is below the build plate would be moved up again.
    assert [node.callDecoration("getZOffset") for node in nodes] == [None, None, pytest.approx(-4)]


def test_keepRotationAndScale(application):
    node = _box(20, -30, bottom = 5, height = 40)
    _load(application, "test.3mf", node)
    node.rotate(Quaternion.fromAngleAxis(1.5707963, Vector.Unit_X))
    node.scale(Vector(2, 2, 2))
    node.translate(Vector(7, 8, 9))

    CuraApplication.resetAllTranslation(application)

    assert _place(node) == (20, -30, 5)
    assert node.getBoundingBox().height == pytest.approx(20)
    assert node.getBoundingBox().depth == pytest.approx(80)


def test_ungrouped(application):
    """The parts of a group also have a position in the file, which counts when they're not in the group any more."""
    parts = [_box(10, 0), _box(30, 0, bottom = 15)]
    group = _group(*parts)
    group.setPosition(Vector(-50, 0, 40))
    _load(application, "test.3mf", group)
    group.translate(Vector(7, 8, 9))

    CuraApplication.resetAllTranslation(application)
    assert _place(group) == (-50, 40, 0)
    assert [_place(part) for part in parts] == [(-40, 40, 0), (-20, 40, 15)]

    for part in parts:
        part.setParent(group.getParent())
        part.translate(Vector(70, 80, 90))
    CuraApplication.resetAllTranslation(application)
    assert [_place(part) for part in parts] == [(-40, 40, 0), (-20, 40, 15)]


def test_otherModelsToTheMiddle(application):
    """Models from another type of file, from a project that is opened as models, copies, and groups that the user made."""
    from_stl, original, from_project, part = _box(20, -30), _box(20, -30), _box(20, -30), _box(20, -30)
    _load(application, "test.stl", from_stl)
    _load(application, "test.3mf", original, part)
    application._read_operation_is_project_file = True
    application._open_project_mode = "open_as_model"
    _load(application, "test.3mf", from_project)
    root = application.getController().getScene().getRoot()
    copied = deepcopy(original)
    copied.callDecoration("setBuildPlateNumber", 0)
    copied.setParent(root)
    group = _group(part)
    group.setParent(root)
    group.setPosition(Vector(5, 0, 5))

    CuraApplication.resetAllTranslation(application)

    assert _place(original) == (20, -30, 0)
    assert [_place(node) for node in (from_stl, from_project, copied, group)] == [(0, 0, 0)] * 4


def test_belowBuildPlate(application):
    """A model that the user moved below the build plate goes back on it."""
    node = _box(20, -30)
    _load(application, "test.3mf", node)
    node.translate(Vector(0, -6, 0))
    node.addDecorator(ZOffsetDecorator())
    node.callDecoration("setZOffset", -6)

    CuraApplication.resetAllTranslation(application)

    assert _place(node) == (20, -30, 0)
    assert node.callDecoration("getZOffset") is None
