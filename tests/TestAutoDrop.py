# Copyright (c) 2026 UltiMaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock, patch

import pytest

from UM.Math.Vector import Vector
from UM.Mesh.MeshBuilder import MeshBuilder
from UM.Operations.OperationStack import OperationStack
from UM.Scene.SceneNode import SceneNode
from UM.Scene.SceneNodeDecorator import SceneNodeDecorator
from cura.PlatformPhysics import PlatformPhysics
from cura.Scene.CuraSceneNode import CuraSceneNode


def test_scaledModelStopsMovingAfterDrop(application: MagicMock) -> None:
    root = SceneNode()
    node = CuraSceneNode(parent = root, no_setting_override = True)
    mesh = MeshBuilder()
    mesh.addCube(10, 134, 10)
    node.setMeshData(mesh.build())
    node.setPosition(Vector(0, 250, 0))
    node.setScale(Vector(1, 875 / 134, 1))

    controller = application.getController()
    controller.getScene().getRoot.return_value = root
    application.getOperationStack.return_value = OperationStack(controller)
    application.getPreferences().getValue.side_effect = lambda key: key == "physics/automatic_drop_down"

    with patch("UM.Application.Application.getInstance", return_value = application), \
            patch("cura.PlatformPhysics.ConvexHullDecorator", SceneNodeDecorator):
        physics = PlatformPhysics(controller, application.getBuildVolume())
        physics._onChangeTimerFinished()
        assert node.getBoundingBox().bottom == pytest.approx(0, abs = 0.0001)

        # Another move would cancel a slice started after the drop.
        position = node.getPosition().y
        physics._onChangeTimerFinished()
        assert node.getPosition().y == position
