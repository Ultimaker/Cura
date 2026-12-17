# Copyright (c) 2015 Ultimaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.

import numpy

from cura.LayerData import LayerData


class LayerDataBuilder:
    """Builds the `cura.LayerData.LayerData` of the toolpaths, path after path."""

    def __init__(self) -> None:
        self._paths: dict[int, list[tuple]] = {}  # The paths of each layer
        self._heights: dict[int, float] = {}
        self._thicknesses: dict[int, float] = {}

    def addLayer(self, layer: int) -> None:
        """Declare a layer, that can stay empty."""
        if layer not in self._paths:
            self._paths[layer] = []

    def setLayerHeight(self, layer: int, height: float) -> None:
        """Set the height of a layer, in the unit of the source: microns for the engine, mm for g-code."""
        self.addLayer(layer)
        self._heights[layer] = height

    def setLayerThickness(self, layer: int, thickness: float) -> None:
        """Set the thickness of a layer, in the same unit as its height."""
        self.addLayer(layer)
        self._thicknesses[layer] = thickness

    def addPath(self, layer: int, extruder: int, points: numpy.ndarray, line_types: numpy.ndarray, line_widths: numpy.ndarray,
                line_thicknesses: numpy.ndarray, line_feedrates: numpy.ndarray, print_attributes: numpy.ndarray | None = None) -> None:
        """Add a path to a layer. The arrays are not copied, they should not be modified after this.

        :param layer: The number of the layer.
        :param extruder: The extruder of the path.
        :param points: The N + 1 points of the path, (N + 1, 3).
        :param line_types: The types of the N segments, see LineTypes.
        :param line_widths: The widths of the N segments.
        :param line_thicknesses: The thicknesses of the N segments.
        :param line_feedrates: The feedrates of the N segments.
        :param print_attributes: The print attribute flags of the N segments (see PrintSegmentAttributes), no attribute if not given.
        """
        if len(points) < 2:
            return  # No segment

        self.addLayer(layer)
        self._paths[layer].append((extruder, points, line_types, line_widths, line_thicknesses, line_feedrates, print_attributes))

    def build(self, material_color_map: numpy.ndarray) -> LayerData:
        """Return the layer data as `cura.LayerData.LayerData`.

        :param material_color_map: [r, g, b, a] for each extruder row.
        """

        layer_numbers = list(range(max(self._paths) + 1)) if self._paths else []  # The layers that were not declared are empty
        entry_count = sum(len(path[1]) for layer in self._paths for path in self._paths[layer])

        points = numpy.zeros((entry_count, 3), dtype = numpy.float32)
        line_widths = numpy.zeros(entry_count, dtype = numpy.float32)
        line_thicknesses = numpy.zeros(entry_count, dtype = numpy.float32)
        line_feedrates = numpy.zeros(entry_count, dtype = numpy.float32)
        line_types = numpy.zeros(entry_count, dtype = numpy.uint8)
        print_attributes = numpy.zeros(entry_count, dtype = numpy.uint8)  # Only the 8 first flags of PrintSegmentAttributes
        arrays = (points, line_types, line_widths, line_thicknesses, line_feedrates, print_attributes)
        path_starts, path_extruders, layer_starts = self._fillArrays(layer_numbers, arrays)

        path_starts = numpy.array(path_starts, dtype = numpy.int32)
        flags, extruders = self._buildFlagsAndExtruders(entry_count, path_starts, path_extruders)

        return LayerData(points, line_widths, line_thicknesses, line_feedrates, line_types, extruders, print_attributes, flags,
                         path_starts, numpy.array(layer_starts, dtype = numpy.int32),
                         numpy.array([self._heights.get(layer, 0.0) for layer in layer_numbers], dtype = numpy.float64),
                         numpy.array([self._thicknesses.get(layer, 0.0) for layer in layer_numbers], dtype = numpy.float64),
                         numpy.asarray(material_color_map, dtype = numpy.float32))

    def _fillArrays(self, layer_numbers: list[int], arrays: tuple[numpy.ndarray, ...]) -> tuple[list[int], list[int], list[int]]:
        """Copy the paths of the layers, one after the other, in the arrays of the entries.

        :param arrays: The points, line types, widths, thicknesses, feedrates and print attributes of the entries.
        :return: The first entry of each path, the extruder of each path, and the first entry of each layer followed by the number of entries.
        """
        points, line_types, line_widths, line_thicknesses, line_feedrates, print_attributes = arrays
        path_starts = []
        path_extruders = []
        layer_starts = []
        entry_offset = 0

        for layer in layer_numbers:
            layer_starts.append(entry_offset)

            for extruder, path_points, path_types, widths, thicknesses, feedrates, attributes in self._paths.get(layer, ()):
                path_end = entry_offset + len(path_points) - 1  # The end point of the last segment has its entry too
                points[entry_offset:path_end + 1] = path_points
                line_types[entry_offset:path_end] = path_types.ravel()
                line_widths[entry_offset:path_end] = widths.ravel()
                line_thicknesses[entry_offset:path_end] = thicknesses.ravel()
                line_feedrates[entry_offset:path_end] = feedrates.ravel()

                if attributes is not None and len(attributes) > 0:  # One value for all the segments, or one for each one
                    print_attributes[entry_offset:path_end] = attributes

                path_starts.append(entry_offset)
                path_extruders.append(extruder)
                entry_offset = path_end + 1

        layer_starts.append(entry_offset)
        return path_starts, path_extruders, layer_starts

    @staticmethod
    def _buildFlagsAndExtruders(entry_count: int, path_starts: numpy.ndarray, path_extruders: list[int]) -> tuple[numpy.ndarray, numpy.ndarray]:
        """The flags (see LayerData.Flag*) and the extruders of all the entries, from the first entry and the extruder of each path."""
        if len(path_starts) == 0:
            return numpy.zeros(0, dtype = numpy.uint8), numpy.zeros(0, dtype = numpy.uint8)

        path_ends = numpy.append(path_starts[1:], entry_count)  # The first entry after each path
        flags = numpy.zeros(entry_count, dtype = numpy.uint8)
        flags[path_starts] |= LayerData.FlagFirstPoint
        flags[path_ends - 2] |= LayerData.FlagLastSegment
        flags[path_ends - 1] |= LayerData.FlagEndPoint
        extruders = numpy.repeat(numpy.array(path_extruders, dtype = numpy.uint8), path_ends - path_starts)

        return flags, extruders
