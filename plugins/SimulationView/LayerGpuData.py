# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import numpy
from typing import List

from UM.Logger import Logger
from UM.View.GL.BufferTexture import BufferTexture
from UM.View.GL.OpenGL import OpenGL
from UM.View.GL.ShaderProgram import ShaderProgram

from cura.LayerData import LayerData
from cura.LineTypes import LineTypes


class LayerGpuData:
    """The toolpaths of a :py:class:`cura.LayerData.LayerData`, as buffer textures in the memory of the GPU, to be read by the shaders of
    the 3D layer view (layers3d_*.shader).

    The first textures hold the entries of the layer data, 24 bytes for each one: the positions (RGB32F), the dimensions of
    the segments (RGBA16F: width, thickness, feedrate) and their types, extruders, print attributes and flags (RGBA8UI).

    The other ones are lists of the places where something has to be added to the tubes of the segments, that depend only on the
    toolpaths: the tips of the ends of the paths, the joints of the turns and the cubes that mark some starts of paths (R32UI).

    There is a limit to the size of a buffer texture: when the data is too big, only the first layers that fit are uploaded.
    """

    # Number of vertices that are drawn for each entry (the strip that makes a tube), see layers3d_tube.shader.
    TubeVertexCount = 14

    TextureUnitPositions = 0
    TextureUnitDimensions = 1
    TextureUnitMeta = 2
    TextureUnitTips = 3
    TextureUnitJoints = 4
    TextureUnitStarts = 5

    __straight_turn_angle = 2.0  # The turns of less than this angle (degrees) are not joined: the gap would be invisible.

    @classmethod
    def getStraightTurnDot(cls) -> float:
        return float(numpy.cos(numpy.radians(cls.__straight_turn_angle)))

    __chunk_size = 1 << 22  # The number of entries that are processed at once, to limit the temporary memory

    def __init__(self, layer_data: LayerData) -> None:
        """Upload the layer data. An OpenGL context has to be current."""

        self.entry_count = self._getUploadedEntryCount(layer_data)
        self._textures = []  # type: List[BufferTexture]

        n = self.entry_count
        if n == 0:
            self.tip_entries = self.joint_entries = self.start_entries = numpy.zeros(0, dtype = numpy.uint32)
            self.tip_count = self.joint_count = self.start_count = 0
            return

        points = numpy.ascontiguousarray(layer_data.points[:n])
        dimensions = numpy.empty((n, 4), dtype = numpy.float16)
        dimensions[:, 0] = layer_data.line_widths[:n]
        dimensions[:, 1] = layer_data.line_thicknesses[:n]
        dimensions[:, 2] = layer_data.line_feedrates[:n]
        dimensions[:, 3] = 0
        meta = numpy.empty((n, 4), dtype = numpy.uint8)
        meta[:, 0] = layer_data.line_types[:n]
        meta[:, 1] = layer_data.extruders[:n]
        meta[:, 2] = layer_data.print_attributes[:n]
        meta[:, 3] = layer_data.flags[:n]

        self.positions = self._createTexture(points, BufferTexture.Format.RGB32F)
        self.dimensions = self._createTexture(dimensions, BufferTexture.Format.RGBA16F)
        self.meta = self._createTexture(meta, BufferTexture.Format.RGBA8UI)
        del dimensions, meta

        tips, joints, starts = self._findPlacesToComplete(layer_data, n)
        tips.sort()  # Like the others, to find the ones of a range of entries with a binary search
        self.tip_entries = tips  # Tip values (entry * 2 + 1 for the end), joint entries and start entries
        self.joint_entries = joints
        self.start_entries = starts
        self.tip_count = len(tips)
        self.joint_count = len(joints)
        self.start_count = len(starts)
        self.tips = self._createTexture(self._notEmpty(tips), BufferTexture.Format.R32UI)
        self.joints = self._createTexture(self._notEmpty(joints), BufferTexture.Format.R32UI)
        self.starts = self._createTexture(self._notEmpty(starts), BufferTexture.Format.R32UI)

        size = sum(texture.getSizeInBytes() for texture in self._textures)
        Logger.log("d", "Uploaded %d points of toolpaths (%d tips, %d joints, %d starts) to the GPU, using %.1f MB", n, self.tip_count, self.joint_count, self.start_count, size / 1e6)

    @staticmethod
    def _notEmpty(values: numpy.ndarray) -> numpy.ndarray:
        """A buffer cannot be empty."""
        return values if len(values) > 0 else numpy.zeros(1, dtype = numpy.uint32)

    def _createTexture(self, data: numpy.ndarray, texture_format: int) -> BufferTexture:
        texture = BufferTexture(data, texture_format)
        self._textures.append(texture)
        return texture

    @classmethod
    def _getUploadedEntryCount(cls, layer_data: LayerData) -> int:
        """The number of entries that can be given to the GPU: all of them, or only the ones of the first layers when they are too many"""

        total = layer_data.getEntryCount()
        # The limit of the size of the textures, and the number of vertices that can be drawn at once (a signed 32 bits integer)
        limit = min(BufferTexture.getMaxTexelCount(), (2 ** 31 - 1) // cls.TubeVertexCount)
        if total <= limit:
            return total

        count = 0
        for layer_number in layer_data.getLayers():
            layer_end = layer_data.getLayerEntryRange(layer_number)[1]
            if layer_end > limit:
                break
            count = layer_end
        Logger.log("w", "There are too many segments to show them all in the layer view: %d points of toolpaths, and the limit of this machine is %d. Only the first %d are shown.", total, limit, count)
        return count

    def _findPlacesToComplete(self, layer_data: LayerData, entry_count: int):
        """Find the places where tips, joints and start cubes are needed, as lists of entries, for the entries of all the chunks"""

        tips = []
        joints = []
        starts = []
        straight_dot = self.getStraightTurnDot()
        for chunk_start in range(0, entry_count, self.__chunk_size):
            chunk_end = min(chunk_start + self.__chunk_size + 1, entry_count)  # One more entry to see the next segment
            chunk_tips, chunk_joints, chunk_starts = self._findInChunk(layer_data, chunk_start, chunk_end, min(chunk_start + self.__chunk_size, entry_count), straight_dot)
            tips.append(chunk_tips)
            joints.append(chunk_joints)
            starts.append(chunk_starts)
        return tuple(numpy.concatenate(parts).astype(numpy.uint32) if parts else numpy.zeros(0, dtype = numpy.uint32) for parts in (tips, joints, starts))

    @staticmethod
    def _findInChunk(layer_data: LayerData, begin: int, end: int, own_end: int, straight_dot: float):
        """Find the places in the entries from `begin` to `end`, only for the ones until `own_end`."""

        flags = layer_data.flags[begin:end]
        types = layer_data.line_types[begin:end]
        points = layer_data.points[begin:end]
        size = end - begin
        own = own_end - begin  # The number of entries that belong to this chunk

        is_segment = (flags & LayerData.FlagEndPoint) == 0
        is_travel = numpy.isin(types, LineTypes.TravelTypes)
        extrusion = is_segment & ~is_travel
        degenerate = numpy.zeros(size, dtype = bool)  # The segments without length are not drawn
        degenerate[:-1] = numpy.all(points[1:] == points[:-1], axis = 1)
        degenerate &= is_segment
        usable = extrusion & ~degenerate
        first = (flags & LayerData.FlagFirstPoint) != 0
        last = (flags & LayerData.FlagLastSegment) != 0

        # The tips: the extrusions that have a free end: no previous or next segment, or one that is of another type (it can be a travel move,
        # that can be hidden) or that is not drawn. The tips that depend on the user settings (the visibility) are found by the shader.
        previous_differs = numpy.ones(size, dtype = bool)
        previous_differs[1:] = (types[1:] != types[:-1]) | degenerate[:-1]
        next_differs = numpy.ones(size, dtype = bool)
        next_differs[:-1] = (types[:-1] != types[1:]) | degenerate[1:]
        start_tips = numpy.flatnonzero(usable & (first | previous_differs))
        end_tips = numpy.flatnonzero(usable & (last | next_differs))
        start_tips = start_tips[start_tips < own]
        end_tips = end_tips[end_tips < own]
        tips = numpy.concatenate((start_tips * 2, end_tips * 2 + 1)) + begin * 2

        # The joints: between two consecutive extrusions of a path, when the turn is not negligible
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
        joined = usable[:-1] & usable[1:] & ~last[:-1]
        dots = numpy.ones(size - 1, dtype = numpy.float32)
        dots[:-1] = normal_x[:-1] * normal_x[1:] + normal_z[:-1] * normal_z[1:]
        turning = numpy.flatnonzero(joined & (dots < straight_dot))
        joints = turning[turning < own] + begin

        # The cubes that mark the start of the paths of the outer walls and of the supports
        start_types = (types == LineTypes.Inset0Type) | (types == LineTypes.SupportType)
        starts = numpy.flatnonzero(usable & start_types & (first | previous_differs))
        starts = starts[starts < own] + begin
        return tips, joints, starts

    def bind(self, shader: ShaderProgram) -> None:
        """Set the textures of the data to the shader, that gets all of them whatever the ones it really uses"""

        if self.entry_count == 0:
            return
        shader.setTexture(self.TextureUnitPositions, self.positions)
        shader.setTexture(self.TextureUnitDimensions, self.dimensions)
        shader.setTexture(self.TextureUnitMeta, self.meta)
        shader.setTexture(self.TextureUnitTips, self.tips)
        shader.setTexture(self.TextureUnitJoints, self.joints)
        shader.setTexture(self.TextureUnitStarts, self.starts)

    def destroy(self) -> None:
        """Free the GPU memory. An OpenGL context has to be current."""
        for texture in self._textures:
            texture.destroy()
        self._textures = []
        self.entry_count = 0
