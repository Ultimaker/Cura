# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock, patch

from UM.Application import Application
from plugins.PostProcessingPlugin.scripts.DisplayInfoOnLCD import DisplayInfoOnLCD


def test_lcd_statistics_for_ascii_post_processors(application):
    stack = application.getGlobalContainerStack()
    stack.getProperty.side_effect = lambda key, _: {"machine_extruder_count": 2, "layer_height_0": 0.2}[key]
    stack.extruderList = [MagicMock(), MagicMock()]
    for extruder, temperature in zip(stack.extruderList, [210, 220]):
        extruder.getProperty.side_effect = lambda key, _, temp = temperature: {
            "material_print_temperature": temp, "material_bed_temperature": 60,
            "material_diameter": 1.75, "machine_nozzle_size": 0.4
        }[key]
        extruder.material.getMetaDataEntry.return_value = "PLA"
    application.getPrintInformation().materialLengths = [1.0, 2.0]
    application.getPrintInformation().materialWeights = [3.0, 6.0]
    application.getPreferences().getValue.return_value = "€"

    script = DisplayInfoOnLCD()
    settings = {"display_option": "filename_layer", "electricity_cost": 0.25, "printer_power_usage": 1000}
    with patch.object(Application, "getInstance", return_value = application), \
            patch.object(script, "getSettingValueByKey", side_effect = settings.get):
        header = script.execute([";TIME:3600\n;Filament used: 3m\n"])[0]
        assert script.getElectricCostLine() == "Electric Cost: €0.25"

    assert header.isascii()
    assert "210C" in header and "220C" in header and "60C" in header
    assert "EUR 0.25" in header
