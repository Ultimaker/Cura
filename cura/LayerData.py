# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import numpy
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Sequence, Tuple

from UM.Mesh.MeshBuilder import MeshBuilder
from UM.Mesh.MeshData import MeshData

from cura.LayerRenderData import LayerRenderData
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

    FlagFirstPoint = 1  # The entry is the first point of a path.
    FlagLastSegment = 2  # The entry is the start of the last segment of a path.
    FlagEndPoint = 4  # The entry is the end point of a path: it does not start a segment.

    def __init__(self, points: numpy.ndarray, line_widths: numpy.ndarray, line_thicknesses: numpy.ndarray,
                 line_feedrates: numpy.ndarray, line_types: numpy.ndarray, extruders: numpy.ndarray,
                 print_attributes: numpy.ndarray, flags: numpy.ndarray, path_starts: numpy.ndarray,
                 layer_numbers: numpy.ndarray, layer_starts: numpy.ndarray, layer_heights: numpy.ndarray,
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
        :param layer_numbers: The numbers of the layers, in increasing order.
        :param layer_starts: The index of the first entry of each layer, followed by the total number of entries.
        :param layer_heights: The heights of the layers, as given by the source (microns for the engine, mm for g-code).
        :param layer_thicknesses: The thicknesses of the layers, with the same unit as the heights.
        :param material_colors: The [r, g, b, a] of each extruder, (E, 4) float32.
        """
        self.points = points
        self.line_widths = line_widths
        self.line_thicknesses = line_thicknesses
        self.line_feedrates = line_feedrates
        self.line_types = line_types
        self.extruders = extruders
        self.print_attributes = print_attributes
        self.flags = flags
        self.path_starts = path_starts
        self._layer_numbers = layer_numbers
        self._layer_starts = layer_starts
        self._layer_heights = layer_heights
        self._layer_thicknesses = layer_thicknesses
        self.material_colors = material_colors

        self._layer_indices = {int(number): index for index, number in enumerate(layer_numbers)}
        # The number of paths of each layer, to know the number of segments of each layer: one entry is the end point of each path
        path_index_of_layer_start = numpy.searchsorted(path_starts, layer_starts, side = "left")
        self._layer_segment_counts = numpy.diff(layer_starts) - numpy.diff(path_index_of_layer_start)
        self._path_index_of_layer_start = path_index_of_layer_start

        self._segment_entries_cache = None  # type: Optional[Tuple[int, numpy.ndarray, numpy.ndarray]]
        self._legacy_mesh_data = None  # type: Optional[MeshData]
        self._render_data = None  # type: Optional[LayerRenderData]
        self._render_data_lock = threading.Lock()
        self._type_statistics = self._calculateTypeStatistics()

    def getEntryCount(self) -> int:
        """The total number of entries, the points of all the paths."""
        return len(self.points)

    def getSegmentCount(self) -> int:
        """The total number of line segments."""
        return int(self._layer_segment_counts.sum())

    # --- layers

    def getLayers(self) -> List[int]:
        """The numbers of the layers, in increasing order. Some of them can be empty."""
        return [int(number) for number in self._layer_numbers]

    def hasLayer(self, layer_number: int) -> bool:
        return layer_number in self._layer_indices

    def getLayerHeight(self, layer_number: int) -> float:
        """The height of a layer, as given by the source: in microns for the engine, in mm for g-code."""
        return float(self._layer_heights[self._layer_indices[layer_number]])

    def getLayerThickness(self, layer_number: int) -> float:
        """The thickness of a layer, with the same unit as its height."""
        return float(self._layer_thicknesses[self._layer_indices[layer_number]])

    def getLayerEntryRange(self, layer_number: int) -> Tuple[int, int]:
        """The range of entries of the layer: from the first entry (included) to the last one (excluded)."""
        index = self._layer_indices[layer_number]
        return int(self._layer_starts[index]), int(self._layer_starts[index + 1])

    def getLayerSegmentCount(self, layer_number: int) -> int:
        """The number of line segments of a layer."""
        index = self._layer_indices.get(layer_number)
        return 0 if index is None else int(self._layer_segment_counts[index])

    def getLayerEntryEnd(self, layer_number: int) -> int:
        """The index of the first entry after the layer (0 if the layer does not exist)"""
        return self.getLayerEntryRange(layer_number)[1] if layer_number in self._layer_indices else 0

    # --- segments

    def _getLayerPaths(self, layer_number: int) -> Tuple[numpy.ndarray, numpy.ndarray]:
        """The first entry of each path of the layer and the cumulated number of segments at the end of each path"""
        if self._segment_entries_cache is not None and self._segment_entries_cache[0] == layer_number:
            return self._segment_entries_cache[1], self._segment_entries_cache[2]

        index = self._layer_indices[layer_number]
        layer_end = self._layer_starts[index + 1]
        starts = self.path_starts[self._path_index_of_layer_start[index]:self._path_index_of_layer_start[index + 1]]
        ends = numpy.concatenate((starts[1:], [layer_end]))
        cumulated_segments = numpy.cumsum(ends - starts - 1)  # A path has one entry more than segments
        self._segment_entries_cache = (layer_number, starts, cumulated_segments)
        return starts, cumulated_segments

    def getSegmentEntry(self, layer_number: int, segment_index: int) -> int:
        """The entry of a segment of a layer.

        :param segment_index: The index of the segment in the layer, 0 is the first one. It is limited to the last segment.
        :return: The index of the entry that starts the segment, or -1 if the layer has no segment.
        """
        if self.getLayerSegmentCount(layer_number) == 0:
            return -1
        starts, cumulated_segments = self._getLayerPaths(layer_number)
        segment_index = min(max(segment_index, 0), int(cumulated_segments[-1]) - 1)
        path = int(numpy.searchsorted(cumulated_segments, segment_index, side = "right"))
        segments_before = int(cumulated_segments[path - 1]) if path > 0 else 0
        return int(starts[path]) + segment_index - segments_before

    def getLayerSegmentEntries(self, layer_number: int) -> numpy.ndarray:
        """The entries that start a segment, in the layer."""
        start, end = self.getLayerEntryRange(layer_number)
        return start + numpy.flatnonzero((self.flags[start:end] & self.FlagEndPoint) == 0)

    def getLayerSegmentLengths(self, layer_number: int) -> numpy.ndarray:
        """The lengths of all the segments of a layer, in mm."""
        entries = self.getLayerSegmentEntries(layer_number)
        return numpy.linalg.norm(self.points[entries + 1] - self.points[entries], axis = 1)

    def getLayerSegmentFeedrates(self, layer_number: int) -> numpy.ndarray:
        """The feedrates of all the segments of a layer."""
        return self.line_feedrates[self.getLayerSegmentEntries(layer_number)]

    def getHeadPosition(self, layer_number: int, path: float) -> Optional[numpy.ndarray]:
        """The position of the print head in a layer, after having done a given number of segments.

        :param path: The number of segments done, it can be fractional to be in the middle of a segment.
        :return: The position, or None if the layer has no segment.
        """
        segment_count = self.getLayerSegmentCount(layer_number)
        if segment_count == 0:
            return None
        segment = int(numpy.floor(path))
        ratio = path - segment
        if segment >= segment_count:
            segment = segment_count - 1
            ratio = 1.0
        entry = self.getSegmentEntry(layer_number, segment)
        start = self.points[entry]
        return start + (self.points[entry + 1] - start) * ratio

    # The statistics of the segments of each line type, in this order: minimum and maximum feedrate, minimum and maximum width, maximum thickness,
    # minimum of the non-zero thicknesses, minimum and maximum flow rate.
    __statistics_count = 8
    __statistics_chunk_size = 1 << 22

    def _calculateTypeStatistics(self) -> Dict[int, numpy.ndarray]:
        """Calculate the statistics of the segments of each line type once, so that the ranges of values of the visible ones can be found quickly."""

        def chunk_statistics(begin: int) -> Dict[int, numpy.ndarray]:
            end = min(begin + self.__statistics_chunk_size, len(self.points))
            is_segment = (self.flags[begin:end] & self.FlagEndPoint) == 0
            types = self.line_types[begin:end]
            result = {}
            for line_type in numpy.unique(types[is_segment]):
                selected = is_segment & (types == line_type)
                feedrates = self.line_feedrates[begin:end][selected]
                widths = self.line_widths[begin:end][selected]
                thicknesses = self.line_thicknesses[begin:end][selected]
                flow_rates = feedrates * widths * thicknesses
                non_zero_thicknesses = thicknesses[thicknesses != 0]
                result[int(line_type)] = numpy.array([
                    feedrates.min(), feedrates.max(), widths.min(), widths.max(), thicknesses.max(),
                    non_zero_thicknesses.min() if non_zero_thicknesses.size > 0 else numpy.inf, flow_rates.min(), flow_rates.max()], dtype = numpy.float64)
            return result

        begins = list(range(0, len(self.points), self.__statistics_chunk_size))
        if len(begins) <= 1:
            chunk_results = [chunk_statistics(begin) for begin in begins]
        else:
            with ThreadPoolExecutor(max_workers = min(len(begins), os.cpu_count() or 1, 8)) as executor:  # numpy releases the GIL on the big arrays
                chunk_results = list(executor.map(chunk_statistics, begins))

        statistics = {}  # type: Dict[int, numpy.ndarray]
        for chunk_result in chunk_results:
            for line_type, values in chunk_result.items():
                if line_type not in statistics:
                    statistics[line_type] = values
                else:
                    merged = statistics[line_type]
                    merged[[0, 2, 5, 6]] = numpy.minimum(merged[[0, 2, 5, 6]], values[[0, 2, 5, 6]])
                    merged[[1, 3, 4, 7]] = numpy.maximum(merged[[1, 3, 4, 7]], values[[1, 3, 4, 7]])
        return statistics

    def getValueRanges(self, visible_line_types: Sequence[int], extrusion_line_types: Sequence[int]) -> Optional[Dict[str, float]]:
        """The ranges of the values of the segments that are visible, to scale the color schemes.

        :param visible_line_types: The types of the segments that are visible.
        :param extrusion_line_types: The visible types that are not travel moves.
        :return: The maximum and minimum of the "feedrate", "line_width", "thickness" (non-zero values only) and
                 "flow_rate" (only of the extrusions), or None if no segment is visible. The values that cannot be calculated
                 are not in the dictionary.
        """
        visible = [self._type_statistics[line_type] for line_type in set(int(t) for t in visible_line_types) if line_type in self._type_statistics]
        if not visible:
            return None
        statistics = numpy.stack(visible)
        result = {
            "min_feedrate": float(statistics[:, 0].min()),
            "max_feedrate": float(statistics[:, 1].max()),
            "min_line_width": float(statistics[:, 2].min()),
            "max_line_width": float(statistics[:, 3].max()),
            "max_thickness": float(statistics[:, 4].max())
        }
        min_thickness = float(statistics[:, 5].min())
        if min_thickness != numpy.inf:
            result["min_thickness"] = min_thickness
        extrusions = [self._type_statistics[line_type] for line_type in set(int(t) for t in extrusion_line_types) if line_type in self._type_statistics]
        if extrusions:
            extrusion_statistics = numpy.stack(extrusions)
            result["min_flow_rate"] = float(extrusion_statistics[:, 6].min())
            result["max_flow_rate"] = float(extrusion_statistics[:, 7].max())
        return result

    # --- the data that is calculated to render the layer view

    def getRenderData(self) -> LayerRenderData:
        """The data calculated to render the layer view. It is created the first time, and it can take a few seconds for a big model: call it from
        a thread as soon as the layer data exists, so that it is ready when the view needs it."""
        with self._render_data_lock:
            if self._render_data is None:
                self._render_data = LayerRenderData.create(self)
            elif self._render_data.dimensions is None or self._render_data.meta is None:
                self._render_data.dimensions, self._render_data.meta = LayerRenderData.pack(self)
            return self._render_data

    def releaseRenderData(self) -> None:
        """Free the memory of the big arrays of the render data (they are calculated again if needed), for example once they are uploaded to the GPU."""
        with self._render_data_lock:
            if self._render_data is not None:
                self._render_data.dimensions = None
                self._render_data.meta = None

    # --- the representation for the compatibility mode: lines that do not share their vertices, and meshes

    def getLegacyMeshData(self) -> MeshData:
        """The segments as a mesh of lines, for the compatibility mode: two vertices for each segment, with the attributes of the shader.
        The range of indices of each layer are given by :py:meth:`getLegacyElementCounts`."""

        if self._legacy_mesh_data is None:
            entries = numpy.flatnonzero((self.flags & self.FlagEndPoint) == 0)
            vertices = numpy.empty((len(entries) * 2, 3), dtype = numpy.float32)
            vertices[0::2] = self.points[entries]
            vertices[1::2] = self.points[entries + 1]

            def perVertex(values: numpy.ndarray) -> numpy.ndarray:
                return numpy.repeat(values[entries].astype(numpy.float32), 2)

            attributes = {
                "extruders": {"value": perVertex(self.extruders), "opengl_name": "a_extruder", "opengl_type": "float"},
                "line_types": {"value": perVertex(self.line_types), "opengl_name": "a_line_type", "opengl_type": "float"},
                "print_attributes": {"value": perVertex(self.print_attributes), "opengl_name": "a_print_attributes", "opengl_type": "float"}
            }
            self._legacy_mesh_data = MeshData(vertices = vertices, indices = numpy.arange(len(vertices), dtype = numpy.int32), attributes = attributes)
        return self._legacy_mesh_data

    def getLegacyElementCounts(self) -> Dict[int, int]:
        """The number of indices of each layer in the mesh of :py:meth:`getLegacyMeshData`, in layer order."""
        return {int(number): int(count) * 2 for number, count in zip(self._layer_numbers, self._layer_segment_counts)}

    # Defines the two triplets of local point indices to use to draw the two faces for each line segment in createLayerMesh
    __index_pattern = numpy.array([[0, 3, 2, 0, 1, 3]], dtype = numpy.int32)
    __jump_types = (LineTypes.NoneType, ) + LineTypes.TravelTypes
    __flat_types = (LineTypes.SkinType, LineTypes.InfillType, LineTypes.SupportInfillType, LineTypes.SupportInterfaceType)

    def createLayerMesh(self, layer_number: int) -> MeshData:
        """Create a mesh with the extrusions of a layer (not the travel moves), as flat ribbons, with the color of their type."""
        return self._createLayerMeshOrJumps(layer_number, True)

    def createLayerJumps(self, layer_number: int) -> MeshData:
        """Create a mesh with the travel moves of a layer, as flat ribbons, with the color of their type."""
        return self._createLayerMeshOrJumps(layer_number, False)

    def _createLayerMeshOrJumps(self, layer_number: int, make_mesh: bool) -> MeshData:
        builder = MeshBuilder()

        entries = self.getLayerSegmentEntries(layer_number)
        line_types = self.line_types[entries]
        is_jump = numpy.isin(line_types, self.__jump_types)
        keep = numpy.logical_not(is_jump) if make_mesh else is_jump
        entries = entries[keep]
        line_types = line_types[keep]
        line_count = len(entries)
        if line_count == 0:
            return builder.build()

        start_points = self.points[entries].copy()
        end_points = self.points[entries + 1].copy()
        # Shift the heights according to previous implementation.
        if make_mesh:
            shifted = numpy.isin(line_types, self.__flat_types)
            start_points[shifted, 1] -= 0.01
            end_points[shifted, 1] -= 0.01
        else:
            start_points[:, 1] += 0.01
            end_points[:, 1] += 0.01

        # The horizontal normals, scaled by half the line widths to offset the points
        delta = end_points - start_points
        lengths = numpy.hypot(delta[:, 0], delta[:, 2])
        lengths[lengths == 0.0] = 1.0
        normals = numpy.zeros_like(delta)
        normals[:, 0] = -delta[:, 2] / lengths
        normals[:, 2] = delta[:, 0] / lengths
        normals *= (self.line_widths[entries] / 2)[:, numpy.newaxis]

        # Create 4 points to draw each line segment: the start and end points, moved to both sides
        f_points = numpy.stack((start_points - normals, end_points - normals, start_points + normals, end_points + normals), axis = 1).reshape((-1, 3))
        f_indices = (self.__index_pattern + numpy.arange(0, 4 * line_count, 4, dtype = numpy.int32).reshape((-1, 1))).reshape((-1, 3))
        default_colors = numpy.array([variants[0] for variants in LineTypes.getColorMap()], dtype = numpy.float32)
        f_colors = numpy.repeat(default_colors[line_types], 4, 0)

        builder.reserveFaceAndVertexCount(2 * line_count, 4 * line_count)
        builder.addFacesWithColor(f_points, f_indices, f_colors)
        return builder.build()
