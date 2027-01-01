# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import patch

from PyQt6.QtGui import QImage

from UM.Application import Application
from UM.Math.AxisAlignedBox import AxisAlignedBox
from UM.Math.Vector import Vector
from UM.Scene.SceneNode import SceneNode
from cura.Snapshot import Snapshot


def test_imageBoundaries():
    image = QImage(13, 8, QImage.Format.Format_ARGB32)
    image.fill(0)
    # Both a color channel and alpha alone count, including at the image edge.
    image.setPixel(12, 2, 0x00000001)
    image.setPixel(3, 7, 0xff000000)
    assert Snapshot.getImageBoundaries(image) == (3, 12, 2, 7)


def test_snapshotRetryLeavesSceneUnchanged(application):
    scene = application.getController().getScene()
    scene.getActiveCamera().getWindowSize.return_value = (32, 24)
    root = SceneNode()
    scene.getRoot.return_value = root
    empty = QImage(32, 24, QImage.Format.Format_ARGB32)
    empty.fill(0)
    rendered = empty.copy()
    rendered.fill(0xff123456)
    bounds = AxisAlignedBox(maximum = Vector(1, 1, 1))

    with patch.object(Application, "getInstance", return_value = application), \
            patch.object(Snapshot, "nodeBounds", return_value = bounds), \
            patch("cura.Snapshot.PreviewPass") as preview:
        preview.return_value.getOutput.side_effect = [empty, rendered]
        result = Snapshot.snapshot(8, 8, number_of_attempts = 1)

    assert result is not None and result.pixel(4, 4) == 0xff123456
    assert not root.getChildren()
