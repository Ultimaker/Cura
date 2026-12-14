# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import math
import numpy
from typing import NamedTuple

from UM.Logger import Logger
from UM.View.GL.BufferTexture import BufferTexture
from UM.View.GL.ShaderProgram import ShaderProgram

from cura.LayerChunks import LayerChunks
from cura.LayerData import LayerData
from cura.LineTypes import LineTypes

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


class LayerGpuData:
    """The toolpaths of a `cura.LayerData.LayerData`, as buffer textures in the memory of the GPU, to be read by the shaders of
    the 3D layer view (layers3d_*.shader).

    The first textures hold the entries of the layer data, 24 bytes for each one: the positions (RGB32F), the dimensions of
    the segments (RGBA16F: width, thickness, feedrate) and their types, extruders, print attributes and flags (RGBA8UI).

    The other ones are lists of the places where something has to be added to the tubes of the segments, that depend only on the
    toolpaths: the tips of the ends of the paths, the joints of the turns and the cubes that mark some starts of paths (R32UI).

    The dimensions and meta arrays and the lists are calculated from the layer data when it is uploaded, by chunks of consecutive entries that
    are handled by several threads (see `cura.LayerChunks.LayerChunks`).

    There is a limit to the size of a buffer texture: when the data is too big, only the first layers that fit are uploaded.
    """

    StraightTurnAngle: float = 2.0  # The turns of less than this angle (degrees) do not need a joint: the gap would be invisible.
    StraightTurnDot: float = math.cos(math.radians(StraightTurnAngle))  # The dot product of the normals of two segments that turn by this angle

    # The number of vertices that are drawn for each entry (the strip that makes a tube), and for each joint, tip and start cube (see layers3d_*.shader)
    TubeVertexCount: int = 14
    JointVertexCount: int = 6
    TipVertexCount: int = 12
    StartVertexCount: int = 14

    __texture_unit_positions: int = 0
    __texture_unit_dimensions: int = 1
    __texture_unit_meta: int = 2
    __texture_unit_tips: int = 3
    __texture_unit_joints: int = 4
    __texture_unit_starts: int = 5

    def __init__(self, layer_data: LayerData) -> None:
        """Upload the layer data. An OpenGL context has to be current."""

        tips, joints, starts = self._findPlaces(layer_data)
        self.entry_count: int = self._getUploadedEntryCount(layer_data, tips)
        self._textures: list[BufferTexture] = []
        self.tip_entries: numpy.ndarray = numpy.zeros(0, dtype = numpy.uint32)
        self.joint_entries: numpy.ndarray = self.tip_entries
        self.start_entries: numpy.ndarray = self.tip_entries

        if self.entry_count == 0:
            return

        dimensions, meta = self._packEntries(layer_data, self.entry_count)  # Only needed for the upload
        self._positions: BufferTexture = self._createTexture(layer_data.points[:self.entry_count], BufferTexture.Format.RGB32F)
        self._dimensions: BufferTexture = self._createTexture(dimensions, BufferTexture.Format.RGBA16F)
        self._meta: BufferTexture = self._createTexture(meta, BufferTexture.Format.RGBA8UI)

        # The lists are sorted: only keep the entries that are uploaded. Their copy stays in the memory, to find the ones of a range of entries.
        self.tip_entries = tips[:numpy.searchsorted(tips, 2 * self.entry_count, side = "left")]
        self.joint_entries = joints[:numpy.searchsorted(joints, self.entry_count, side = "left")]
        self.start_entries = starts[:numpy.searchsorted(starts, self.entry_count, side = "left")]

        self._tips: BufferTexture = self._createTexture(self.tip_entries, BufferTexture.Format.R32UI)
        self._joints: BufferTexture = self._createTexture(self.joint_entries, BufferTexture.Format.R32UI)
        self._starts: BufferTexture = self._createTexture(self.start_entries, BufferTexture.Format.R32UI)

    @staticmethod
    def _findPlaces(layer_data: LayerData) -> tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]:
        """Find the places of the tips, joints and starts of the toolpaths, as sorted uint32 lists: the tips at the free ends of the paths (the
        entry of the segment * 2, + 1 for the tip at the end of the segment), the joints at the turns (the entry of the first segment of the turn)
        and the cubes that mark some starts of paths (the entry of the first segment). It can take a second for a big model."""
        entry_count = layer_data.getEntryCount()

        def find_in_chunk(begin: int, end: int) -> tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]:
            # One more entry before and two after, to see the segments that are around the ones of this chunk
            return LayerGpuData._findPlacesInChunk(layer_data, max(begin - 1, 0), min(end + 2, entry_count), begin, end)

        chunk_places = LayerChunks.map(entry_count, find_in_chunk)
        place_lists = [numpy.concatenate([result[i] for result in chunk_places]) if chunk_places else numpy.zeros(0, dtype = numpy.uint32) for i in range(3)]

        return place_lists[0], place_lists[1], place_lists[2]

    @staticmethod
    def _packEntries(layer_data: LayerData, entry_count: int) -> tuple[numpy.ndarray, numpy.ndarray]:
        """Pack the data of the first entries to be read by the shaders: the dimensions (N, 4) float16 (width, thickness, feedrate, unused) and the
        meta (N, 4) uint8 (type, extruder, print attributes, flags). The arrays are big: do not keep them longer than needed."""
        dimensions = numpy.empty((entry_count, 4), dtype = numpy.float16)
        meta = numpy.empty((entry_count, 4), dtype = numpy.uint8)

        def pack_chunk(begin: int, end: int) -> None:
            dimensions[begin:end, 0] = layer_data.line_widths[begin:end]
            dimensions[begin:end, 1] = layer_data.line_thicknesses[begin:end]
            dimensions[begin:end, 2] = layer_data.line_feedrates[begin:end]
            dimensions[begin:end, 3] = 0
            meta[begin:end, 0] = layer_data.line_types[begin:end]
            meta[begin:end, 1] = layer_data.extruders[begin:end]
            meta[begin:end, 2] = layer_data.print_attributes[begin:end]
            meta[begin:end, 3] = layer_data.flags[begin:end]

        LayerChunks.map(entry_count, pack_chunk)

        return dimensions, meta

    @staticmethod
    def _findPlacesInChunk(layer_data: LayerData, begin: int, end: int, own_begin: int, own_end: int) -> tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]:
        """Find the tips, joints and starts of the entries from `begin` to `end`, only for the ones from `own_begin` to `own_end`."""
        flags = layer_data.flags[begin:end]
        types = layer_data.line_types[begin:end]
        points = layer_data.points[begin:end]
        window_size = end - begin

        is_segment = (flags & LayerData.FlagEndPoint) == 0
        extrusion = is_segment & ~_TRAVEL_TABLE[types]
        degenerate = numpy.zeros(window_size, dtype = bool)  # The segments without length are not drawn
        degenerate[:-1] = numpy.all(points[1:] == points[:-1], axis = 1)
        degenerate &= is_segment
        usable = extrusion & ~degenerate

        # The segments next to the ones that are drawn: the tips that depend on the user settings (the visibility) are found by the shader
        previous_differs = numpy.ones(window_size, dtype = bool)
        previous_differs[1:] = (types[1:] != types[:-1]) | degenerate[:-1]
        next_differs = numpy.ones(window_size, dtype = bool)
        next_differs[:-1] = (types[:-1] != types[1:]) | degenerate[1:]

        chunk = _Chunk(types, points, usable, (flags & LayerData.FlagFirstPoint) != 0, (flags & LayerData.FlagLastSegment) != 0,
                       previous_differs, next_differs, begin, own_begin - begin, own_end - begin)

        # Smaller to join with the ones of the other chunks
        return (LayerGpuData._findTips(chunk).astype(numpy.uint32), LayerGpuData._findJoints(chunk).astype(numpy.uint32),
                LayerGpuData._findStarts(chunk).astype(numpy.uint32))

    @staticmethod
    def _findTips(chunk: _Chunk) -> numpy.ndarray:
        """The extrusions that have a free end: no previous or next segment, or one that is of another type (it can be a travel move,
        that can be hidden) or that is not drawn. As entry * 2, + 1 for the tip at the end of the segment."""
        start_tips = numpy.flatnonzero(chunk.usable & (chunk.first | chunk.previous_differs))
        end_tips = numpy.flatnonzero(chunk.usable & (chunk.last | chunk.next_differs))
        tips = numpy.concatenate((chunk.keepOwn(start_tips) * 2, chunk.keepOwn(end_tips) * 2 + 1))

        return numpy.sort(tips)

    @staticmethod
    def _findJoints(chunk: _Chunk) -> numpy.ndarray:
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

        return chunk.keepOwn(numpy.flatnonzero(joined & (dots < LayerGpuData.StraightTurnDot)))

    @staticmethod
    def _findStarts(chunk: _Chunk) -> numpy.ndarray:
        """The starts of the paths of the outer walls and of the supports, that are marked by a cube."""
        start_types = (chunk.types == LineTypes.Inset0Type) | (chunk.types == LineTypes.SupportType)
        return chunk.keepOwn(numpy.flatnonzero(chunk.usable & start_types & (chunk.first | chunk.previous_differs)))

    def _createTexture(self, data: numpy.ndarray, texture_format: BufferTexture.Format) -> BufferTexture:
        """Upload an array as a buffer texture. A buffer cannot be empty, so an empty array is replaced by a single texel of zeros."""
        if data.size == 0:
            data = numpy.zeros((1,) + data.shape[1:], dtype = data.dtype)

        texture = BufferTexture(data, texture_format)
        self._textures.append(texture)

        return texture

    @classmethod
    def _getUploadedEntryCount(cls, layer_data: LayerData, tip_entries: numpy.ndarray) -> int:
        """The number of entries that can be given to the GPU: all of them, or only the ones of the first layers when they are too many"""

        total_entry_count = layer_data.getEntryCount()

        # Limit both point entries and tip candidates, as well as the draw's vertex count.
        texture_limit = BufferTexture.getMaxTexelCount()
        entry_limit = min(texture_limit, (2 ** 31 - 1) // cls.TubeVertexCount)
        if len(tip_entries) > texture_limit:
            # Exclude the entry containing the first tip that would exceed the texture limit.
            entry_limit = min(entry_limit, int(tip_entries[texture_limit]) // 2)
        if total_entry_count <= entry_limit:
            return total_entry_count

        uploaded_entry_count = 0
        for layer_number in range(layer_data.getLayerCount()):
            layer_end = layer_data.getLayerEntryRange(layer_number)[1]

            if layer_end > entry_limit:
                break

            uploaded_entry_count = layer_end

        Logger.error(f"There are too many segments to show them all in the layer view: {total_entry_count} points of toolpaths, and the limit of this machine is {entry_limit}. Only the first {uploaded_entry_count} are shown.")

        return uploaded_entry_count

    def bind(self, shader: ShaderProgram) -> None:
        """Set the textures of the data to the shader, that gets all of them whatever the ones it really uses"""

        if self.entry_count == 0:
            return

        shader.setTexture(self.__texture_unit_positions, self._positions)
        shader.setTexture(self.__texture_unit_dimensions, self._dimensions)
        shader.setTexture(self.__texture_unit_meta, self._meta)
        shader.setTexture(self.__texture_unit_tips, self._tips)
        shader.setTexture(self.__texture_unit_joints, self._joints)
        shader.setTexture(self.__texture_unit_starts, self._starts)

    def destroy(self) -> None:
        """Free the GPU memory. An OpenGL context has to be current."""
        for texture in self._textures:
            texture.destroy()

        self._textures = []
        self.entry_count = 0
