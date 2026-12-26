# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import Mock

import pytest

from plugins.GCodeReader.FlavorParser import FlavorParser, Position, PositionOptional


@pytest.mark.parametrize("separator", [" ", "\t", " \t "])
def test_move_parameters_follow_word_separator(separator: str) -> None:
    parser = Mock(spec = FlavorParser)
    position = Position(0, 0, 0, 0, [0])
    line = separator.join(["G1", "X2.5", "Y-3", "Z0.2", "F600", "E1"]) + "; X99"

    FlavorParser.processGCode(parser, 1, line, position, [])

    parser._gCode1.assert_called_once_with(position, PositionOptional(2.5, -3, 0.2, 10, 1), [])
