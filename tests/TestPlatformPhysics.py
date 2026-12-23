# Copyright (c) 2026 UltiMaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import patch

from UM.Math.Vector import Vector
from UM.Mesh.MeshBuilder import MeshBuilder
from UM.Operations.OperationStack import OperationStack
from UM.Operations.TranslateOperation import TranslateOperation
from UM.Scene.SceneNode import SceneNode
from UM.Scene.SceneNodeDecorator import SceneNodeDecorator
from cura.PlatformPhysics import PlatformPhysics
from cura.Scene.CuraSceneNode import CuraSceneNode


def test_redoAfterMeshHeightChange(application):
    root = SceneNode()
    node = CuraSceneNode(parent = root, no_setting_override = True)
    controller = application.getController()
    controller.getScene().getRoot.return_value = root
    stack = OperationStack(controller)
    application.getOperationStack.return_value = stack
    application.getPreferences().getValue.side_effect = lambda key: key == "physics/automatic_drop_down"

    with patch("UM.Application.Application.getInstance", return_value = application), \
            patch("cura.PlatformPhysics.ConvexHullDecorator", SceneNodeDecorator):
        physics = PlatformPhysics(controller, application.getBuildVolume())
        original = MeshBuilder()
        original.addCube(10, 6, 10)
        node.setMeshData(original.build())
        node.setPosition(Vector(0, 3, 0))
        TranslateOperation(node, Vector(12, 0, 0)).push()

        # Reload replaces the mesh without changing the saved transform of the move.
        taller = MeshBuilder()
        taller.addCube(10, 8, 10)
        node.setMeshData(taller.build())
        physics._onChangeTimerFinished()

        stack.undo()
        physics._onChangeTimerFinished()
        assert node.getBoundingBox().bottom == 0
        assert node.getPosition().x == 0
        assert stack.canRedo()

        stack.redo()
        physics._onChangeTimerFinished()
        assert node.getBoundingBox().bottom == 0
        assert node.getPosition().x == 12
