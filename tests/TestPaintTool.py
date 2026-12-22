# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock, patch

from UM.Logger import Logger
from plugins.PaintTool.PaintTool import PaintTool


def test_createBrushPenForFace():
    tool = MagicMock(_brush_shape = PaintTool.Brush.Shape.FACE)
    with patch.object(Logger, "error") as error:
        PaintTool._createBrushPen(tool)
        error.assert_not_called()
