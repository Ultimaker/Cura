# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import math
import numpy
import os
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple, TYPE_CHECKING

from cura.LineTypes import LineTypes

if TYPE_CHECKING:
    from cura.LayerData import LayerData

_TRAVEL_TABLE: numpy.ndarray = numpy.zeros(256, dtype = bool)  # By line type, faster than numpy.isin()
_TRAVEL_TABLE[list(LineTypes.TravelTypes)] = True


class _Chunk(NamedTuple):
    """The entries of a part of the layer data, with the ones that follow and precede it to see their neighbours, and what is found out of them."""
    types: numpy.ndarray
    points: numpy.ndarray
    usable: numpy.ndarray  # The extrusions that have a length: the only ones that are drawn with tips and joints
    first: numpy.ndarray  # The first point of a path
    last: numpy.ndarray  # The last segment of a path
    previous_differs: numpy.ndarray  # There is no previous segment, or it has another type or is not drawn
    next_differs: numpy.ndarray  # There is no next segment, or it has another type or is not drawn
    begin: int  # The index in the layer data of the first entry
    own_begin: int  # The first and last (excluded) entries of this chunk, in the arrays of the chunk: the others are only there to see their neighbours
    own_end: int

    def keepOwn(self, entries: numpy.ndarray) -> numpy.ndarray:
        """Only keep the entries that belong to this chunk, and give them as indices of the layer data."""
        return entries[(entries >= self.own_begin) & (entries < self.own_end)] + self.begin


class LayerRenderData:
    """The data that the 3D layer view needs in addition to the arrays of the :py:class:`cura.LayerData.LayerData` to render it, calculated
    from them. It does not depend on OpenGL, so it can be created by any thread, as soon as the layer data exists.

    * The dimensions of the segments, as half floats (width, thickness, feedrate, unused), for each entry.
    * The types, extruders, print attributes and flags of the entries, as 4 bytes for each one.
    * The lists of the places where something has to be added to the tubes of the segments, that depend only on the toolpaths: the tips at
      the free ends of the paths, the joints at the turns, and the cubes that mark some of the starts of the paths. They are sorted.
      A tip is in the list as the entry of its segment * 2, + 1 for the tip at the end of the segment.

    The positions of the entries are the ones of the layer data (:py:attr:`cura.LayerData.LayerData.points`).

    To keep the processing as fast as possible, the entries are processed by chunks of consecutive entries: each one is handled by a thread,
    and the temporary arrays only have its size.
    """

    StraightTurnAngle: float = 2.0  # The turns of less than this angle (degrees) do not need a joint: the gap would be invisible.
    StraightTurnDot: float = math.cos(math.radians(StraightTurnAngle))  # The dot product of the normals of two segments that turn by this angle
    ChunkSize: int = 1 << 22  # The number of entries of a chunk (4M)
    MaxWorkers: int = min(os.cpu_count() or 1, 8)  # The maximum number of threads processing chunks. More than 8 use more memory (60 to 100 MB of temporary arrays each) and are not faster, the work is limited by the memory speed

    def __init__(self, dimensions: numpy.ndarray | None, meta: numpy.ndarray | None, tip_entries: numpy.ndarray,
                 joint_entries: numpy.ndarray, start_entries: numpy.ndarray) -> None:
        self.dimensions: numpy.ndarray | None = dimensions  # (N, 4) float16
        self.meta: numpy.ndarray | None = meta  # (N, 4) uint8
        self.tip_entries: numpy.ndarray = tip_entries  # uint32
        self.joint_entries: numpy.ndarray = joint_entries  # uint32
        self.start_entries: numpy.ndarray = start_entries  # uint32

    @classmethod
    def create(cls, layer_data: "LayerData") -> "LayerRenderData":
        """Calculate the render data of the layer data, with several threads for a big one."""
        count = layer_data.getEntryCount()
        dimensions = numpy.empty((count, 4), dtype = numpy.float16)
        meta = numpy.empty((count, 4), dtype = numpy.uint8)
        straight_dot = cls.StraightTurnDot

        def process(begin: int) -> tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]:
            own_end = min(begin + cls.ChunkSize, count)
            cls._pack(layer_data, begin, own_end, dimensions, meta)
            # One more entry before and two after, to see the segments that are around the ones of this chunk
            return cls._findPlaces(layer_data, max(begin - 1, 0), min(own_end + 2, count), begin, own_end, straight_dot)

        results = cls._map(process, list(range(0, count, cls.ChunkSize)))
        lists = [numpy.concatenate([result[i] for result in results]) if results else numpy.zeros(0, dtype = numpy.uint32) for i in range(3)]

        return cls(dimensions, meta, lists[0], lists[1], lists[2])

    @classmethod
    def pack(cls, layer_data: "LayerData") -> tuple[numpy.ndarray, numpy.ndarray]:
        """Calculate again the dimensions and the meta arrays (they can be released when they are not needed anymore)."""
        count = layer_data.getEntryCount()
        dimensions = numpy.empty((count, 4), dtype = numpy.float16)
        meta = numpy.empty((count, 4), dtype = numpy.uint8)

        cls._map(lambda begin: cls._pack(layer_data, begin, min(begin + cls.ChunkSize, count), dimensions, meta), list(range(0, count, cls.ChunkSize)))

        return dimensions, meta

    @classmethod
    def _map(cls, function, items: list[int]) -> list:
        """Run a function for each item, in parallel when it is worth it: numpy releases the GIL for the big arrays."""
        if len(items) <= 1:
            return [function(item) for item in items]
        with ThreadPoolExecutor(max_workers = min(len(items), cls.MaxWorkers)) as executor:
            return list(executor.map(function, items))

    @staticmethod
    def _pack(layer_data: "LayerData", begin: int, end: int, dimensions: numpy.ndarray, meta: numpy.ndarray) -> None:
        dimensions[begin:end, 0] = layer_data.line_widths[begin:end]
        dimensions[begin:end, 1] = layer_data.line_thicknesses[begin:end]
        dimensions[begin:end, 2] = layer_data.line_feedrates[begin:end]
        dimensions[begin:end, 3] = 0
        meta[begin:end, 0] = layer_data.line_types[begin:end]
        meta[begin:end, 1] = layer_data.extruders[begin:end]
        meta[begin:end, 2] = layer_data.print_attributes[begin:end]
        meta[begin:end, 3] = layer_data.flags[begin:end]

    @classmethod
    def _findPlaces(cls, layer_data: "LayerData", begin: int, end: int, own_begin: int, own_end: int, straight_dot: float) -> tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]:
        """Find the tips, joints and starts of the entries from `begin` to `end`, only for the ones from `own_begin` to `own_end`."""
        from cura.LayerData import LayerData  # Circular import

        flags = layer_data.flags[begin:end]
        types = layer_data.line_types[begin:end]
        points = layer_data.points[begin:end]
        size = end - begin

        is_segment = (flags & LayerData.FlagEndPoint) == 0
        extrusion = is_segment & ~_TRAVEL_TABLE[types]
        degenerate = numpy.zeros(size, dtype = bool)  # The segments without length are not drawn
        degenerate[:-1] = numpy.all(points[1:] == points[:-1], axis = 1)
        degenerate &= is_segment
        usable = extrusion & ~degenerate

        # The segments next to the ones that are drawn: the tips that depend on the user settings (the visibility) are found by the shader
        previous_differs = numpy.ones(size, dtype = bool)
        previous_differs[1:] = (types[1:] != types[:-1]) | degenerate[:-1]
        next_differs = numpy.ones(size, dtype = bool)
        next_differs[:-1] = (types[:-1] != types[1:]) | degenerate[1:]

        chunk = _Chunk(types, points, usable, (flags & LayerData.FlagFirstPoint) != 0, (flags & LayerData.FlagLastSegment) != 0,
                           previous_differs, next_differs, begin, own_begin - begin, own_end - begin)

        # Smaller to join with the ones of the other chunks
        return (cls._findTips(chunk).astype(numpy.uint32), cls._findJoints(chunk, straight_dot).astype(numpy.uint32),
                cls._findStarts(chunk).astype(numpy.uint32))

    @staticmethod
    def _findTips(chunk: _Chunk) -> numpy.ndarray:
        """The extrusions that have a free end: no previous or next segment, or one that is of another type (it can be a travel move,
        that can be hidden) or that is not drawn. As entry * 2, + 1 for the tip at the end of the segment."""
        start_tips = numpy.flatnonzero(chunk.usable & (chunk.first | chunk.previous_differs))
        end_tips = numpy.flatnonzero(chunk.usable & (chunk.last | chunk.next_differs))
        tips = numpy.concatenate((chunk.keepOwn(start_tips) * 2, chunk.keepOwn(end_tips) * 2 + 1))

        return numpy.sort(tips)

    @staticmethod
    def _findJoints(chunk: _Chunk, straight_dot: float) -> numpy.ndarray:
        """The first segment of each pair of consecutive extrusions of a path, when the turn is not negligible."""
        points = chunk.points

        if len(points) < 2:
            return numpy.zeros(0, dtype = numpy.int64)

        delta_x = points[1:, 0] - points[:-1, 0]
        delta_z = points[1:, 2] - points[:-1, 2]
        normal_x = delta_z
        normal_z = -delta_x
        length = numpy.hypot(normal_x, normal_z)
        vertical = length == 0.0
        normal_x[vertical] = 1.0
        normal_z[vertical] = -1.0
        length[vertical] = numpy.sqrt(2.0)
        normal_x /= length
        normal_z /= length
        joined = chunk.usable[:-1] & chunk.usable[1:] & ~chunk.last[:-1]
        dots = numpy.ones(len(points) - 1, dtype = numpy.float32)
        dots[:-1] = normal_x[:-1] * normal_x[1:] + normal_z[:-1] * normal_z[1:]

        return chunk.keepOwn(numpy.flatnonzero(joined & (dots < straight_dot)))

    @staticmethod
    def _findStarts(chunk: _Chunk) -> numpy.ndarray:
        """The starts of the paths of the outer walls and of the supports, that are marked by a cube."""
        start_types = (chunk.types == LineTypes.Inset0Type) | (chunk.types == LineTypes.SupportType)
        return chunk.keepOwn(numpy.flatnonzero(chunk.usable & start_types & (chunk.first | chunk.previous_differs)))
