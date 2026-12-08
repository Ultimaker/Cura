# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import numpy

from UM.Logger import Logger
from UM.View.GL.BufferTexture import BufferTexture
from UM.View.GL.ShaderProgram import ShaderProgram

from cura.LayerData import LayerData


class LayerGpuData:
    """The toolpaths of a :py:class:`cura.LayerData.LayerData`, as buffer textures in the memory of the GPU, to be read by the shaders of
    the 3D layer view (layers3d_*.shader).

    The first textures hold the entries of the layer data, 24 bytes for each one: the positions (RGB32F), the dimensions of
    the segments (RGBA16F: width, thickness, feedrate) and their types, extruders, print attributes and flags (RGBA8UI).

    The other ones are lists of the places where something has to be added to the tubes of the segments, that depend only on the
    toolpaths: the tips of the ends of the paths, the joints of the turns and the cubes that mark some starts of paths (R32UI).

    All of this is calculated by :py:class:`cura.LayerRenderData.LayerRenderData`: this class only uploads the data.

    There is a limit to the size of a buffer texture: when the data is too big, only the first layers that fit are uploaded.
    """

    # The number of vertices that are drawn for each entry (the strip that makes a tube), and for each joint, tip and start cube (see layers3d_*.shader)
    TubeVertexCount: int = 14
    JointVertexCount: int = 6
    TipVertexCount: int = 12
    StartVertexCount: int = 14

    _TextureUnitPositions: int = 0
    _TextureUnitDimensions: int = 1
    _TextureUnitMeta: int = 2
    _TextureUnitTips: int = 3
    _TextureUnitJoints: int = 4
    _TextureUnitStarts: int = 5

    def __init__(self, layer_data: LayerData) -> None:
        """Upload the layer data. An OpenGL context has to be current."""

        self.entry_count: int = self._getUploadedEntryCount(layer_data)
        self._textures: list[BufferTexture] = []
        self.tip_entries: numpy.ndarray = numpy.zeros(0, dtype = numpy.uint32)
        self.joint_entries: numpy.ndarray = self.tip_entries
        self.start_entries: numpy.ndarray = self.tip_entries

        if self.entry_count == 0:
            return

        render_data = layer_data.getRenderData()
        self._positions: BufferTexture = self._createTexture(layer_data.points[:self.entry_count], BufferTexture.Format.RGB32F)
        self._dimensions: BufferTexture = self._createTexture(render_data.dimensions[:self.entry_count], BufferTexture.Format.RGBA16F)
        self._meta: BufferTexture = self._createTexture(render_data.meta[:self.entry_count], BufferTexture.Format.RGBA8UI)

        # The lists are sorted: only keep the entries that are uploaded. Their copy stays in the memory, to find the ones of a range of entries.
        self.tip_entries = render_data.tip_entries[:numpy.searchsorted(render_data.tip_entries, 2 * self.entry_count, side = "left")]
        self.joint_entries = render_data.joint_entries[:numpy.searchsorted(render_data.joint_entries, self.entry_count, side = "left")]
        self.start_entries = render_data.start_entries[:numpy.searchsorted(render_data.start_entries, self.entry_count, side = "left")]

        self._tips: BufferTexture = self._createTexture(self.tip_entries, BufferTexture.Format.R32UI)
        self._joints: BufferTexture = self._createTexture(self.joint_entries, BufferTexture.Format.R32UI)
        self._starts: BufferTexture = self._createTexture(self.start_entries, BufferTexture.Format.R32UI)

        layer_data.releaseRenderData()  # It is in the GPU now

    def _createTexture(self, data: numpy.ndarray, texture_format: BufferTexture.Format) -> BufferTexture:
        """Upload an array as a buffer texture. A buffer cannot be empty, so an empty array is replaced by a single texel of zeros."""
        if data.size == 0:
            data = numpy.zeros((1,) + data.shape[1:], dtype = data.dtype)

        texture = BufferTexture(data, texture_format)
        self._textures.append(texture)

        return texture

    @classmethod
    def _getUploadedEntryCount(cls, layer_data: LayerData) -> int:
        """The number of entries that can be given to the GPU: all of them, or only the ones of the first layers when they are too many"""

        total = layer_data.getEntryCount()

        # Limit both point entries and tip candidates, as well as the draw's vertex count.
        texture_limit = BufferTexture.getMaxTexelCount()
        limit = min(texture_limit, (2 ** 31 - 1) // cls.TubeVertexCount)
        tip_entries = layer_data.getRenderData().tip_entries
        if len(tip_entries) > texture_limit:
            # Exclude the entry containing the first tip that would exceed the texture limit.
            limit = min(limit, int(tip_entries[texture_limit]) // 2)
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

    def bind(self, shader: ShaderProgram) -> None:
        """Set the textures of the data to the shader, that gets all of them whatever the ones it really uses"""

        if self.entry_count == 0:
            return

        shader.setTexture(self._TextureUnitPositions, self._positions)
        shader.setTexture(self._TextureUnitDimensions, self._dimensions)
        shader.setTexture(self._TextureUnitMeta, self._meta)
        shader.setTexture(self._TextureUnitTips, self._tips)
        shader.setTexture(self._TextureUnitJoints, self._joints)
        shader.setTexture(self._TextureUnitStarts, self._starts)

    def destroy(self) -> None:
        """Free the GPU memory. An OpenGL context has to be current."""
        for texture in self._textures:
            texture.destroy()

        self._textures = []
        self.entry_count = 0
