from collections import defaultdict
from unittest.mock import MagicMock, patch

import pytest

from UM.Application import Application
from UM.Scene.SceneNodeDecorator import SceneNodeDecorator
from cura.LayerPolygon import LayerPolygon
from cura.Settings.ExtruderManager import ExtruderManager


def test_adaptiveLayersPerObject(application: MagicMock) -> None:
    application.getGlobalContainerStack().extruderList[0].getProperty.return_value = 2.85
    colors: defaultdict[int, list[tuple[float, ...]]] = defaultdict(lambda: [(1.0, 1.0, 1.0, 1.0)])
    with (
        patch.object(Application, "getInstance", return_value=application),
        patch.object(ExtruderManager, "getInstance"),
        patch("cura.Scene.CuraSceneNode.SettingOverrideDecorator", SceneNodeDecorator),
        patch.object(LayerPolygon, "getColorMap", return_value=colors),
    ):
        # The reader creates its flavor parsers at import time and needs an application.
        from plugins.GCodeReader.FlavorParser import FlavorParser

        model = """;LAYER_COUNT:3
;LAYER:0
G0 Z0.2
G1 X10 E1
;LAYER:1
G0 Z0.5
G1 X20 E1
;LAYER:2
G0 Z0.6
G1 X30 E1
"""
        node = FlavorParser().processGCodeStream("M83\n" + model + model, "sequential.gcode")

    assert node is not None
    data = node.callDecoration("getLayerData")
    for index, thickness in enumerate([0.2, 0.3, 0.1]):
        polygons = data.getLayer(index).polygons
        assert [p.lineThicknesses.max() for p in polygons] == pytest.approx([thickness, thickness])
