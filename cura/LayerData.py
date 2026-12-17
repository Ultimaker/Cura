# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import numpy
from collections.abc import Sequence

from UM.Mesh.MeshBuilder import MeshBuilder
from UM.Mesh.MeshData import MeshData

from cura.LayerChunks import LayerChunks
from cura.LineTypes import LineTypes


class LayerData:
    """The toolpaths of the layers: all the line segments of all the layers, stored in flat arrays.

    A *path* is a sequence of connected line segments, with the same extruder, in one layer. A path of N segments is made of
    N + 1 points. All the paths are stored one after the other, layer after layer, so that every layer is one contiguous
    range of *entries*. There is one entry for each point of each path:
    * The entry of a point holds the data of the segment that starts at this point, the next entry is the end of the segment.
    * The last entry of each path is only the end point of the last segment, it does not start any segment, and its
      data (other than the position) is not used.

    This is the data that is given as is to the shaders of the layer view.

    Immutable, use :py:class:`cura.LayerDataBuilder.LayerDataBuilder` to create one of these.
    """

    FlagFirstPoint: int = 1  # The entry is the first point of a path.
    FlagLastSegment: int = 2  # The entry is the start of the last segment of a path.
    FlagEndPoint: int = 4  # The entry is the end point of a path: it does not start a segment.

    # The columns of the type statistics that hold a minimum: they are merged with numpy.minimum.
    __statistics_minimum_columns: numpy.ndarray = numpy.array([0, 2, 5, 6])
    # The columns of the type statistics that hold a maximum: they are merged with numpy.maximum.
    __statistics_maximum_columns: numpy.ndarray = numpy.array([1, 3, 4, 7])

    def __init__(self, points: numpy.ndarray, line_widths: numpy.ndarray, line_thicknesses: numpy.ndarray,
                 line_feedrates: numpy.ndarray, line_types: numpy.ndarray, extruders: numpy.ndarray,
                 print_attributes: numpy.ndarray, flags: numpy.ndarray, path_starts: numpy.ndarray,
                 layer_starts: numpy.ndarray, layer_heights: numpy.ndarray,
                 layer_thicknesses: numpy.ndarray, material_colors: numpy.ndarray) -> None:
        """Use the builder to create the layer data.

        All the arrays have one value for each entry, except the layer and path ones, and the material colors.

        :param points: The positions of the points, (N, 3) float32.
        :param line_widths: The widths of the segments (float32), in mm.
        :param line_thicknesses: The thicknesses of the segments (float32), in mm.
        :param line_feedrates: The feedrates of the segments (float32), in mm/s.
        :param line_types: The types of the segments, see LineTypes (uint8).
        :param extruders: The extruder of the segments (uint8).
        :param print_attributes: The print attributes flags of the segments, see PrintSegmentAttributes (uint8).
        :param flags: The flags of the entries, see the Flag* constants (uint8).
        :param path_starts: The index of the first entry of each path, in increasing order.
        :param layer_starts: The index of the first entry of each layer, followed by the total number of entries.
        :param layer_heights: The heights of the layers, as given by the source (microns for the engine, mm for g-code).
        :param layer_thicknesses: The thicknesses of the layers, with the same unit as the heights.
        :param material_colors: The [r, g, b, a] of each extruder, (E, 4) float32.
        """
        self.points: numpy.ndarray = points
        self.line_widths: numpy.ndarray = line_widths
        self.line_thicknesses: numpy.ndarray = line_thicknesses
        self.line_feedrates: numpy.ndarray = line_feedrates
        self.line_types: numpy.ndarray = line_types
        self.extruders: numpy.ndarray = extruders
        self.print_attributes: numpy.ndarray = print_attributes
        self.flags: numpy.ndarray = flags
        self.path_starts: numpy.ndarray = path_starts
        self._layer_starts: numpy.ndarray = layer_starts
        self._layer_heights: numpy.ndarray = layer_heights
        self._layer_thicknesses: numpy.ndarray = layer_thicknesses
        self.material_colors: numpy.ndarray = material_colors

        self._layer_count: int = len(layer_starts) - 1  # The layers are numbered from 0 without gaps, so the number of a layer is its index
        # The number of paths of each layer, to know the number of segments of each layer: one entry is the end point of each path
        path_index_of_layer_start = numpy.searchsorted(path_starts, layer_starts, side = "left")
        self._layer_segment_counts: numpy.ndarray = numpy.diff(layer_starts) - numpy.diff(path_index_of_layer_start)
        self._path_index_of_layer_start: numpy.ndarray = path_index_of_layer_start

        self._segment_entries_cache: tuple[int, numpy.ndarray, numpy.ndarray] | None = None
        self._compatibility_mesh_data: MeshData | None = None
        self._type_statistics: dict[int, numpy.ndarray] = self._calculateTypeStatistics()

    def getEntryCount(self) -> int:
        """The total number of entries, the points of all the paths."""
        return len(self.points)

    def getLayerCount(self) -> int:
        """The number of layers, some of them can be empty. They are numbered from 0 to this number (excluded), without gaps."""
        return self._layer_count

    def hasLayer(self, layer_number: int) -> bool:
        return 0 <= layer_number < self._layer_count

    def getLayerHeight(self, layer_number: int) -> float:
        """The height of a layer, as given by the source: in microns for the engine, in mm for g-code."""
        return float(self._layer_heights[layer_number])

    def getLayerThickness(self, layer_number: int) -> float:
        """The thickness of a layer, with the same unit as its height."""
        return float(self._layer_thicknesses[layer_number])

    def getLayerEntryRange(self, layer_number: int) -> tuple[int, int]:
        """The range of entries of the layer: from the first entry (included) to the last one (excluded)."""
        return int(self._layer_starts[layer_number]), int(self._layer_starts[layer_number + 1])

    def getLayerSegmentCount(self, layer_number: int) -> int:
        """The number of line segments of a layer."""
        return int(self._layer_segment_counts[layer_number]) if self.hasLayer(layer_number) else 0

    def _getLayerPaths(self, layer_number: int) -> tuple[numpy.ndarray, numpy.ndarray]:
        """The first entry of each path of the layer and the number of segments of the layer before each path (the first value is 0)"""
        if self._segment_entries_cache is not None and self._segment_entries_cache[0] == layer_number:
            return self._segment_entries_cache[1], self._segment_entries_cache[2]

        layer_end = self._layer_starts[layer_number + 1]
        layer_path_starts = self.path_starts[self._path_index_of_layer_start[layer_number]:self._path_index_of_layer_start[layer_number + 1]]
        layer_path_ends = numpy.concatenate((layer_path_starts[1:], [layer_end]))
        cumulated_segments = numpy.concatenate(([0], numpy.cumsum(layer_path_ends - layer_path_starts - 1)))  # A path has one entry more than segments
        self._segment_entries_cache = (layer_number, layer_path_starts, cumulated_segments)
        return layer_path_starts, cumulated_segments

    def getSegmentEntry(self, layer_number: int, segment_index: int) -> int:
        """The entry of a segment of a layer.

        :param segment_index: The index of the segment in the layer, 0 is the first one. It is limited to the last segment.
        :return: The index of the entry that starts the segment, or -1 if the layer has no segment.
        """
        segment_count = self.getLayerSegmentCount(layer_number)
        if segment_count == 0:
            return -1
        layer_path_starts, segments_before = self._getLayerPaths(layer_number)
        segment_index = min(max(segment_index, 0), segment_count - 1)
        path = numpy.searchsorted(segments_before, segment_index, side = "right") - 1
        return int(layer_path_starts[path] + segment_index - segments_before[path])

    def getLayerSegmentEntries(self, layer_number: int) -> numpy.ndarray:
        """The entries that start a segment, in the layer."""
        layer_first_entry, layer_end_entry = self.getLayerEntryRange(layer_number)
        return layer_first_entry + numpy.flatnonzero((self.flags[layer_first_entry:layer_end_entry] & self.FlagEndPoint) == 0)

    def getLayerSegmentLengths(self, layer_number: int) -> numpy.ndarray:
        """The lengths of all the segments of a layer, in mm."""
        segment_entries = self.getLayerSegmentEntries(layer_number)
        return numpy.linalg.norm(self.points[segment_entries + 1] - self.points[segment_entries], axis = 1)

    def getLayerSegmentFeedrates(self, layer_number: int) -> numpy.ndarray:
        """The feedrates of all the segments of a layer."""
        return self.line_feedrates[self.getLayerSegmentEntries(layer_number)]

    def getHeadPosition(self, layer_number: int, path: float) -> numpy.ndarray | None:
        """The position of the print head in a layer, after having done a given number of segments.

        :param path: The number of segments done, it can be fractional to be in the middle of a segment.
        :return: The position, or None if the layer has no segment.
        """
        segment_count = self.getLayerSegmentCount(layer_number)

        if segment_count == 0:
            return None

        segment_index = int(numpy.floor(path))
        segment_ratio = path - segment_index

        if segment_index >= segment_count:
            segment_index = segment_count - 1
            segment_ratio = 1.0

        segment_entry = self.getSegmentEntry(layer_number, segment_index)
        segment_start = self.points[segment_entry]
        return segment_start + (self.points[segment_entry + 1] - segment_start) * segment_ratio

    def _calculateTypeStatistics(self) -> dict[int, numpy.ndarray]:
        """
        Calculate the statistics of the segments of each line type once, so that the ranges of values of the visible ones can be found quickly.
        The statistics of the segments of each line type are stored in this order: minimum and maximum feedrate, minimum and maximum width,
        maximum thickness, minimum of the non-zero thicknesses, minimum and maximum flow rate.
        """

        def chunk_statistics(begin: int, end: int) -> dict[int, numpy.ndarray]:
            is_segment = (self.flags[begin:end] & self.FlagEndPoint) == 0
            entry_types = self.line_types[begin:end]
            type_statistics = {}

            for line_type in numpy.unique(entry_types[is_segment]):
                of_line_type = is_segment & (entry_types == line_type)
                feedrates = self.line_feedrates[begin:end][of_line_type]
                widths = self.line_widths[begin:end][of_line_type]
                thicknesses = self.line_thicknesses[begin:end][of_line_type]
                flow_rates = feedrates * widths * thicknesses
                non_zero_thicknesses = thicknesses[thicknesses != 0]
                type_statistics[int(line_type)] = numpy.array([
                    feedrates.min(), feedrates.max(), widths.min(), widths.max(), thicknesses.max(),
                    non_zero_thicknesses.min() if non_zero_thicknesses.size > 0 else numpy.inf, flow_rates.min(), flow_rates.max()], dtype = numpy.float64)

            return type_statistics

        statistics: dict[int, numpy.ndarray] = {}
        for chunk_type_statistics in LayerChunks.map(len(self.points), chunk_statistics):
            for line_type, chunk_values in chunk_type_statistics.items():
                if line_type not in statistics:
                    statistics[line_type] = chunk_values
                else:
                    merged_values = statistics[line_type]
                    minimum_columns, maximum_columns = self.__statistics_minimum_columns, self.__statistics_maximum_columns
                    merged_values[minimum_columns] = numpy.minimum(merged_values[minimum_columns], chunk_values[minimum_columns])
                    merged_values[maximum_columns] = numpy.maximum(merged_values[maximum_columns], chunk_values[maximum_columns])

        return statistics

    def getValueRanges(self, visible_line_types: Sequence[int], extrusion_line_types: Sequence[int]) -> dict[str, float] | None:
        """The ranges of the values of the segments that are visible, to scale the color schemes.

        :param visible_line_types: The types of the segments that are visible.
        :param extrusion_line_types: The visible types that are not travel moves.
        :return: The maximum and minimum of the "feedrate", "line_width", "thickness" (non-zero values only) and
                 "flow_rate" (only of the extrusions), or None if no segment is visible. The values that cannot be calculated
                 are not in the dictionary.
        """
        visible_type_statistics = [self._type_statistics[line_type] for line_type in set(int(t) for t in visible_line_types) if line_type in self._type_statistics]

        if not visible_type_statistics:
            return None

        visible_statistics = numpy.stack(visible_type_statistics)
        value_ranges = {
            "min_feedrate": float(visible_statistics[:, 0].min()),
            "max_feedrate": float(visible_statistics[:, 1].max()),
            "min_line_width": float(visible_statistics[:, 2].min()),
            "max_line_width": float(visible_statistics[:, 3].max()),
            "max_thickness": float(visible_statistics[:, 4].max())
        }
        min_thickness = float(visible_statistics[:, 5].min())

        if min_thickness != numpy.inf:
            value_ranges["min_thickness"] = min_thickness

        extrusion_type_statistics = [self._type_statistics[line_type] for line_type in set(int(t) for t in extrusion_line_types) if line_type in self._type_statistics]

        if extrusion_type_statistics:
            extrusion_statistics = numpy.stack(extrusion_type_statistics)
            value_ranges["min_flow_rate"] = float(extrusion_statistics[:, 6].min())
            value_ranges["max_flow_rate"] = float(extrusion_statistics[:, 7].max())

        return value_ranges

    def getCompatibilityMeshData(self) -> MeshData:
        """The segments as a mesh of lines, for the compatibility mode: two vertices for each segment, with the attributes of the shader.
        The range of indices of each layer are given by `getCompatibilityElementOffsets`."""

        if self._compatibility_mesh_data is None:
            segment_entries = numpy.flatnonzero((self.flags & self.FlagEndPoint) == 0)
            segment_vertices = numpy.empty((len(segment_entries) * 2, 3), dtype = numpy.float32)
            segment_vertices[0::2] = self.points[segment_entries]
            segment_vertices[1::2] = self.points[segment_entries + 1]

            def perVertex(entry_values: numpy.ndarray) -> numpy.ndarray:
                return numpy.repeat(entry_values[segment_entries].astype(numpy.float32), 2)

            attributes = {
                "extruders": {"value": perVertex(self.extruders), "opengl_name": "a_extruder", "opengl_type": "float"},
                "line_types": {"value": perVertex(self.line_types), "opengl_name": "a_line_type", "opengl_type": "float"},
                "print_attributes": {"value": perVertex(self.print_attributes), "opengl_name": "a_print_attributes", "opengl_type": "float"}
            }
            self._compatibility_mesh_data = MeshData(vertices = segment_vertices, indices = numpy.arange(len(segment_vertices), dtype = numpy.int32), attributes = attributes)

        return self._compatibility_mesh_data

    def getCompatibilityElementOffsets(self) -> numpy.ndarray:
        """The index of the first element of each layer in the mesh of `getCompatibilityMeshData`, followed by the total number of elements."""
        return numpy.concatenate(([0], numpy.cumsum(self._layer_segment_counts * 2))).astype(numpy.int64)

    # The two triplets of local point indices that make the two faces of the ribbon (4 points) of a segment, in createCompatibilityLayerMesh
    __ribbon_face_indices: numpy.ndarray = numpy.array([[0, 3, 2, 0, 1, 3]], dtype = numpy.int32)
    __jump_line_types: tuple[int, ...] = (LineTypes.NoneType, ) + LineTypes.TravelTypes  # Drawn as jumps: the travel moves and the segments without type
    __flat_surface_line_types: tuple[int, ...] = (LineTypes.SkinType, LineTypes.InfillType, LineTypes.SupportInfillType, LineTypes.SupportInterfaceType)  # Their ribbons are lowered a little, to not hide the ones that are drawn on them

    def createCompatibilityLayerMesh(self, layer_number: int) -> MeshData:
        """Create a mesh with the extrusions of a layer (not the travel moves) for the top layers of the compatibility mode, as flat ribbons, with the color of their type."""
        return self._createCompatibilityLayerMeshOrJumps(layer_number, True)

    def createCompatibilityLayerJumps(self, layer_number: int) -> MeshData:
        """Create a mesh with the travel moves of a layer for the top layers of the compatibility mode, as flat ribbons, with the color of their type."""
        return self._createCompatibilityLayerMeshOrJumps(layer_number, False)

    def _createCompatibilityLayerMeshOrJumps(self, layer_number: int, make_mesh: bool) -> MeshData:
        mesh_builder = MeshBuilder()

        segment_entries = self.getLayerSegmentEntries(layer_number)
        line_types = self.line_types[segment_entries]
        is_jump = numpy.isin(line_types, self.__jump_line_types)
        kept_segments = numpy.logical_not(is_jump) if make_mesh else is_jump
        segment_entries = segment_entries[kept_segments]
        line_types = line_types[kept_segments]
        segment_count = len(segment_entries)

        if segment_count == 0:
            return mesh_builder.build()

        start_points = self.points[segment_entries].copy()
        end_points = self.points[segment_entries + 1].copy()

        # Shift the heights according to previous implementation.
        if make_mesh:
            lowered_segments = numpy.isin(line_types, self.__flat_surface_line_types)
            start_points[lowered_segments, 1] -= 0.01
            end_points[lowered_segments, 1] -= 0.01
        else:
            start_points[:, 1] += 0.01
            end_points[:, 1] += 0.01

        # The horizontal normals, scaled by half the line widths to offset the points
        segment_deltas = end_points - start_points
        segment_lengths = numpy.hypot(segment_deltas[:, 0], segment_deltas[:, 2])
        segment_lengths[segment_lengths == 0.0] = 1.0
        segment_normals = numpy.zeros_like(segment_deltas)
        segment_normals[:, 0] = -segment_deltas[:, 2] / segment_lengths
        segment_normals[:, 2] = segment_deltas[:, 0] / segment_lengths
        segment_normals *= (self.line_widths[segment_entries] / 2)[:, numpy.newaxis]

        # Create 4 points to draw each line segment: the start and end points, moved to both sides
        ribbon_vertices = numpy.stack((start_points - segment_normals, end_points - segment_normals, start_points + segment_normals, end_points + segment_normals), axis = 1).reshape((-1, 3))
        ribbon_faces = (self.__ribbon_face_indices + numpy.arange(0, 4 * segment_count, 4, dtype = numpy.int32).reshape((-1, 1))).reshape((-1, 3))
        line_type_colors = numpy.array([variants[0] for variants in LineTypes.getColorMap()], dtype = numpy.float32)
        ribbon_colors = numpy.repeat(line_type_colors[line_types], 4, 0)

        mesh_builder.reserveFaceAndVertexCount(2 * segment_count, 4 * segment_count)
        mesh_builder.addFacesWithColor(ribbon_vertices, ribbon_faces, ribbon_colors)

        return mesh_builder.build()
