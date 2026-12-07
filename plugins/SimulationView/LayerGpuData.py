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

    TextureUnitPositions: int = 0
    TextureUnitDimensions: int = 1
    TextureUnitMeta: int = 2
    TextureUnitTips: int = 3
    TextureUnitJoints: int = 4
    TextureUnitStarts: int = 5

    def __init__(self, layer_data: LayerData) -> None:
        """Upload the layer data. An OpenGL context has to be current."""

        self.entry_count: int = self._getUploadedEntryCount(layer_data)
        self._textures: list[BufferTexture] = []
        self.tip_entries: numpy.ndarray = numpy.zeros(0, dtype = numpy.uint32)
        self.joint_entries: numpy.ndarray = self.tip_entries
        self.start_entries: numpy.ndarray = self.tip_entries
        self.tip_count: int = 0
        self.joint_count: int = 0
        self.start_count: int = 0

        n = self.entry_count
        if n == 0:
            return

        render_data = layer_data.getRenderData()
        self.positions: BufferTexture = self._createTexture(layer_data.points[:n], BufferTexture.Format.RGB32F)
        self.dimensions: BufferTexture = self._createTexture(render_data.dimensions[:n], BufferTexture.Format.RGBA16F)
        self.meta: BufferTexture = self._createTexture(render_data.meta[:n], BufferTexture.Format.RGBA8UI)

        # The lists are sorted: only keep the entries that are uploaded. Their copy stays in the memory, to find the ones of a range of entries.
        self.tip_entries = render_data.tip_entries[:numpy.searchsorted(render_data.tip_entries, 2 * n, side = "left")]
        self.joint_entries = render_data.joint_entries[:numpy.searchsorted(render_data.joint_entries, n, side = "left")]
        self.start_entries = render_data.start_entries[:numpy.searchsorted(render_data.start_entries, n, side = "left")]
        self.tip_count = len(self.tip_entries)
        self.joint_count = len(self.joint_entries)
        self.start_count = len(self.start_entries)
        self.tips: BufferTexture = self._createTexture(self._notEmpty(self.tip_entries), BufferTexture.Format.R32UI)
        self.joints: BufferTexture = self._createTexture(self._notEmpty(self.joint_entries), BufferTexture.Format.R32UI)
        self.starts: BufferTexture = self._createTexture(self._notEmpty(self.start_entries), BufferTexture.Format.R32UI)
        layer_data.releaseRenderData()  # It is in the GPU now

        size = sum(texture.getSizeInBytes() for texture in self._textures)
        Logger.log("d", "Uploaded %d points of toolpaths (%d tips, %d joints, %d starts) to the GPU, using %.1f MB", n, self.tip_count, self.joint_count, self.start_count, size / 1e6)

    @staticmethod
    def _notEmpty(values: numpy.ndarray) -> numpy.ndarray:
        """A buffer cannot be empty."""
        return values if len(values) > 0 else numpy.zeros(1, dtype = numpy.uint32)

    def _createTexture(self, data: numpy.ndarray, texture_format: BufferTexture.Format) -> BufferTexture:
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
