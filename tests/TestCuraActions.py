# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock, patch

import pytest

from UM.Math.AxisAlignedBox import AxisAlignedBox
from UM.Math.Vector import Vector
from UM.Mesh.MeshBuilder import MeshBuilder
from UM.Operations.OperationStack import OperationStack
from UM.Scene.SceneNode import SceneNode
from UM.Scene.Selection import Selection
from cura.CuraActions import CuraActions
from cura.Scene.SliceableObjectDecorator import SliceableObjectDecorator


@pytest.mark.parametrize("rebuild_succeeds", [True, False])
def test_pasteBeforeBuildVolumeIsReady(application: MagicMock, rebuild_succeeds: bool) -> None:
    root = SceneNode()
    original = SceneNode(root)
    duplicate = SceneNode()
    mesh = MeshBuilder()
    mesh.addCube(20, 20, 20, center=Vector(0, 10, 0))
    original.setMeshData(mesh.build())
    duplicate.setMeshData(original.getMeshData())
    application.getController().getScene().getRoot.return_value = root
    stack = OperationStack(application.getController())
    application.getOperationStack.return_value = stack
    reader = application.getMeshFileHandler().getReaderForFile.return_value
    reader.stringToSceneNodes.return_value = [duplicate]

    volume = application.getBuildVolume()
    volume.getBoundingBox.return_value = None
    volume.getShape.return_value = "elliptic"
    bounds = AxisAlignedBox(Vector(-150, 0, -150), Vector(150, 410, 150))

    def rebuild() -> None:
        if rebuild_succeeds:
            volume.getBoundingBox.return_value = bounds

    volume.rebuild.side_effect = rebuild
    with (
        patch("UM.Application.Application.getInstance", return_value=application),
        patch("cura.CuraActions.QApplication"),
    ):
        original.addDecorator(SliceableObjectDecorator())
        actions = CuraActions()
        Selection.add(original)
        try:
            actions.paste()
            volume.rebuild.assert_called_once()
            if not rebuild_succeeds:
                assert root.getChildren() == [original]
                assert Selection.getAllSelectedObjects() == [original]
                assert not stack.canUndo()
                volume.getBoundingBox.return_value = bounds
                actions.paste()

            assert root.getChildren() == [original, duplicate]
            assert Selection.getAllSelectedObjects() == [duplicate]
            assert duplicate.getPosition() != original.getPosition()
            duplicate_bounds = duplicate.getBoundingBox()
            assert duplicate_bounds is not None
            assert bounds.intersectsBox(duplicate_bounds) == AxisAlignedBox.IntersectionResult.FullIntersection
            stack.undo()
            assert root.getChildren() == [original]
        finally:
            Selection.clear()
