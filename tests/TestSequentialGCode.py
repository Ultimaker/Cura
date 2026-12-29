from collections import defaultdict
from unittest.mock import MagicMock, patch

import pytest

from UM.Application import Application
from UM.Scene.SceneNodeDecorator import SceneNodeDecorator
from cura.LayerPolygon import LayerPolygon
from cura.Settings.ExtruderManager import ExtruderManager


@pytest.mark.parametrize("count, numbers", [
    (2, (0, 1, 0, 1)),    # One at a Time
    (1, (-2, 0, -2, 0)),  # Rafts are excluded from the object layer count
    (2, (0, 1, 2, 3)),    # Already renumbered by a post-processor
])
def test_sequentialPreview(application: MagicMock, count: int, numbers: tuple[int, ...]) -> None:
    gcode = """;LAYER_COUNT:{count}
;LAYER:{numbers[0]}
G0 Z0.2
G1 X10 E1
;LAYER:{numbers[1]}
G0 Z0.4
G1 X20 E2
;LAYER_COUNT:{count}
;LAYER:{numbers[2]}
G0 Z0.2
G1 X30 E3
;LAYER:{numbers[3]}
G0 Z0.4
G1 X40 E4""".format(count=count, numbers=numbers)

    application.getGlobalContainerStack().extruderList[0].getProperty.return_value = 2.85
    colors: defaultdict[int, list[tuple[float, ...]]] = defaultdict(lambda: [(1.0, 1.0, 1.0, 1.0)])
    with (
        patch.object(Application, "getInstance", return_value=application),
        patch.object(ExtruderManager, "getInstance"),
        patch("cura.Scene.CuraSceneNode.SettingOverrideDecorator", SceneNodeDecorator),
        patch.object(LayerPolygon, "getColorMap", return_value=colors),
    ):
        # The reader creates its flavor parsers at import time.
        from plugins.GCodeReader.FlavorParser import FlavorParser

        node = FlavorParser().processGCodeStream(gcode, "sequential.gcode")

    assert node is not None
    layers = node.callDecoration("getLayerData").getLayers()
    assert list(layers) == [0, 1, 2, 3]
    assert [layer.polygons[0].data[-1, 0] for layer in layers.values()] == [10, 20, 30, 40]
    assert "".join(node.callDecoration("getGCodeList")) == gcode + "\n"
