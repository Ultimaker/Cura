# Copyright (c) 2021 Ultimaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.
import math

from UM.Math.Color import Color
from UM.Math.Vector import Vector
from UM.Scene.Iterator.DepthFirstIterator import DepthFirstIterator
from UM.Resources import Resources
from UM.Scene.SceneNode import SceneNode
from UM.Scene.ToolHandle import ToolHandle
from UM.Application import Application
from UM.PluginRegistry import PluginRegistry

from UM.View.RenderPass import RenderPass
from UM.View.RenderBatch import RenderBatch
from UM.View.GL.OpenGL import OpenGL
from UM.View.GL.ShaderProgram import ShaderProgram

from cura.Settings.ExtruderManager import ExtruderManager
from cura.LayerData import LayerData
from cura.LayerRenderData import LayerRenderData
from cura.LineTypes import LineTypes

import bisect
import os.path
import numpy
from typing import NamedTuple

## RenderPass used to display g-code paths.
from .LayerGpuData import LayerGpuData
from .NozzleNode import NozzleNode


class _EntryRange(NamedTuple):
    """The entries of the layer data that are drawn, both ends included, see SimulationPass._getEntryRange()"""
    first: int
    last: int
    partial_entry: int  # The segment that is drawn only until the head, -1 if none
    partial_ratio: float  # The ratio of the length of this segment that is drawn
    lower_layers_last: int  # The last entry of the layers below the current one (that are the first ones), -1 if there is none


class _CompatibilityElementOffsets(NamedTuple):
    """The first element of each layer in the mesh of the compatibility mode, see LayerData.getCompatibilityMeshData()"""
    layer_data: LayerData
    layers: list[int]
    offsets: numpy.ndarray


class SimulationPass(RenderPass):
    PartialSegmentThreshold: float = 0.0001  # A segment is considered as complete or empty when the ratio of it that is drawn is this close to it

    def __init__(self, width, height):
        super().__init__("simulationview", width, height)

        self._layer_shader = None  # The shaders of the compatibility mode
        self._layer_shadow_shader = None
        self._top_layers_shader: ShaderProgram | None = None  # Draws the meshes of the top layers of the compatibility mode, with their vertex colors
        self._current_shader = None # This shader will be the shadow or the normal depending if the user wants to see the paths or the layers
        self._shadow: bool = False  # Same for the 3D shaders: draw the layers below the current one as a shadow
        self._shaders: list[ShaderProgram] = []
        self._tube_shader: ShaderProgram | None = None  # The shaders of the 3D mode
        self._joint_shader: ShaderProgram | None = None
        self._tip_shader: ShaderProgram | None = None
        self._start_shader: ShaderProgram | None = None
        self._gpu_data: LayerGpuData | None = None  # The LayerGpuData of the layer data that is shown, with this layer data
        self._gpu_layer_data: LayerData | None = None
        self._compatibility_offsets: _CompatibilityElementOffsets | None = None  # For the layer data that is shown in the compatibility mode
        self._tool_handle_shader = None
        self._nozzle_shader = None
        self._disabled_shader = None
        self._old_current_layer = 0
        self._old_current_path: float = 0.0
        self._switching_layers = True  # Tracking whether the user is moving across layers (True) or across paths (False). If false, lower layers render as shadowy.
        self._gl = OpenGL.getInstance().getBindingsObject()
        self._scene = Application.getInstance().getController().getScene()
        self._extruder_manager = ExtruderManager.getInstance()

        self._layer_view = None
        self._compatibility_mode = None

        self._scene.sceneChanged.connect(self._onSceneChanged)

    def setSimulationView(self, layerview):
        self._layer_view = layerview
        self._compatibility_mode = layerview.getCompatibilityMode()

    def render(self):
        if not self._layer_shader:
            plugin_path = PluginRegistry.getInstance().getPluginPath("SimulationView")
            if self._compatibility_mode:
                self._layer_shader = OpenGL.getInstance().createShaderProgram(os.path.join(plugin_path, "layers.shader"))
                self._layer_shadow_shader = OpenGL.getInstance().createShaderProgram(os.path.join(plugin_path, "layers_shadow.shader"))
                self._current_shader = self._layer_shader
                # The colors by line type are selected by the shader, out of the line type and print attributes of each segment.
                # The compatibility mode shows the line type colors darker.
                self._layer_shader.setUniformValueArray("u_line_type_colors", LineTypes.getColorPalette(0.5))
                self._top_layers_shader = OpenGL.getInstance().createShaderProgram(Resources.getPath(Resources.Shaders, "default.shader"))
                self._shaders = [self._layer_shader, self._layer_shadow_shader]
            else:
                self._tube_shader = OpenGL.getInstance().createShaderProgram(os.path.join(plugin_path, "layers3d_tube.shader"))
                self._joint_shader = OpenGL.getInstance().createShaderProgram(os.path.join(plugin_path, "layers3d_joint.shader"))
                self._tip_shader = OpenGL.getInstance().createShaderProgram(os.path.join(plugin_path, "layers3d_tip.shader"))
                self._start_shader = OpenGL.getInstance().createShaderProgram(os.path.join(plugin_path, "layers3d_start.shader"))
                self._shaders = [self._tube_shader, self._joint_shader, self._tip_shader, self._start_shader]
                self._layer_shader = self._tube_shader
                for shader in self._shaders:
                    shader.setUniformValueArray("u_line_type_colors", LineTypes.getColorPalette(1.0))
                self._joint_shader.setUniformValue("u_straight_dot", LayerRenderData.StraightTurnDot)
        for shader in self._shaders:
            if self._compatibility_mode:
                # Use extruder 0 if the extruder manager reports extruder index -1 (for single extrusion printers)
                shader.setUniformValue("u_active_extruder", float(max(0, self._extruder_manager.activeExtruderIndex)))
            else:
                shader.setUniformValue("u_starts_color", Color(*Application.getInstance().getTheme().getColor("layerview_starts").getRgb()))

        for shader in self._shaders:
            if self._layer_view:
                shader.setUniformValue("u_max_feedrate", self._layer_view.getMaxFeedrate())
                shader.setUniformValue("u_min_feedrate", self._layer_view.getMinFeedrate())
                shader.setUniformValue("u_max_thickness", self._layer_view.getMaxThickness())
                shader.setUniformValue("u_min_thickness", self._layer_view.getMinThickness())
                shader.setUniformValue("u_max_line_width", self._layer_view.getMaxLineWidth())
                shader.setUniformValue("u_min_line_width", self._layer_view.getMinLineWidth())
                shader.setUniformValue("u_max_flow_rate", self._layer_view.getMaxFlowRate())
                shader.setUniformValue("u_min_flow_rate", self._layer_view.getMinFlowRate())
                shader.setUniformValue("u_layer_view_type", self._layer_view.getSimulationViewType())
                shader.setUniformValue("u_extruder_opacity", self._layer_view.getExtruderOpacities())
                shader.setUniformValue("u_show_travel_moves", self._layer_view.getShowTravelMoves())
                shader.setUniformValue("u_show_helpers", self._layer_view.getShowHelpers())
                shader.setUniformValue("u_show_skin", self._layer_view.getShowSkin())
                shader.setUniformValue("u_show_infill", self._layer_view.getShowInfill())
                shader.setUniformValue("u_show_starts", self._layer_view.getShowStarts())
            else:
                #defaults
                shader.setUniformValue("u_max_feedrate", 1)
                shader.setUniformValue("u_min_feedrate", 0)
                shader.setUniformValue("u_max_thickness", 1)
                shader.setUniformValue("u_min_thickness", 0)
                shader.setUniformValue("u_max_flow_rate", 1)
                shader.setUniformValue("u_min_flow_rate", 0)
                shader.setUniformValue("u_max_line_width", 1)
                shader.setUniformValue("u_min_line_width", 0)
                shader.setUniformValue("u_layer_view_type", 1)
                shader.setUniformValue("u_extruder_opacity", [[1, 1, 1, 1], [1, 1, 1, 1], [1, 1, 1, 1], [1, 1, 1, 1]])
                shader.setUniformValue("u_show_travel_moves", 0)
                shader.setUniformValue("u_show_helpers", 1)
                shader.setUniformValue("u_show_skin", 1)
                shader.setUniformValue("u_show_infill", 1)
                shader.setUniformValue("u_show_starts", 1)

        if not self._tool_handle_shader:
            self._tool_handle_shader = OpenGL.getInstance().createShaderProgram(Resources.getPath(Resources.Shaders, "toolhandle.shader"))

        if not self._nozzle_shader:
            self._nozzle_shader = OpenGL.getInstance().createShaderProgram(Resources.getPath(Resources.Shaders, "color.shader"))
            self._nozzle_shader.setUniformValue("u_color", Color(*Application.getInstance().getTheme().getColor("layerview_nozzle").getRgb()))

        if not self._disabled_shader:
            self._disabled_shader = OpenGL.getInstance().createShaderProgram(Resources.getPath(Resources.Shaders, "striped.shader"))
            self._disabled_shader.setUniformValue("u_diffuseColor1", Color(*Application.getInstance().getTheme().getColor("model_unslicable").getRgb()))
            self._disabled_shader.setUniformValue("u_diffuseColor2", Color(*Application.getInstance().getTheme().getColor("model_unslicable_alt").getRgb()))
            self._disabled_shader.setUniformValue("u_width", 50.0)
            self._disabled_shader.setUniformValue("u_opacity", 0.6)

        self.bind()

        tool_handle_batch = RenderBatch(self._tool_handle_shader, type = RenderBatch.RenderType.Overlay, backface_cull = True)
        disabled_batch = RenderBatch(self._disabled_shader)
        head_position = None  # Indicates the current position of the print head
        nozzle_node = None

        for node in DepthFirstIterator(self._scene.getRoot()):

            if isinstance(node, ToolHandle):
                tool_handle_batch.addItem(node.getWorldTransformation(), mesh = node.getSolidMesh())

            elif isinstance(node, NozzleNode):
                nozzle_node = node
                nozzle_node.setVisible(False)  # Don't set to true, we render it separately!

            elif ((getattr(node, "_outside_buildarea", False) or node.callDecoration("isAssignedToDisabledExtruder")) and
                  isinstance(node, SceneNode) and node.getMeshData() and node.isVisible() and not node.callDecoration("isNonPrintingMesh")):
                disabled_batch.addItem(node.getWorldTransformation(copy=False), node.getMeshData())

            elif isinstance(node, SceneNode) and (node.getMeshData() or node.callDecoration("isBlockSlicing")) and node.isVisible():
                layer_data = node.callDecoration("getLayerData")
                if not layer_data:
                    continue

                # Render all layers below a certain number as line mesh instead of vertices.
                if self._layer_view.getCurrentLayer() > -1 and ((not self._layer_view._only_show_top_layers) or (not self._layer_view.getCompatibilityMode())):
                    current_layer = self._layer_view.getCurrentLayer()
                    current_path = self._layer_view.getCurrentPath()
                    if math.isnan(current_path):
                        current_path = 0.0

                    # We look for the position of the head, in the current layer
                    position = layer_data.getHeadPosition(current_layer, current_path) if layer_data.hasLayer(current_layer) else None
                    if position is not None:
                        head_position = Vector(float(position[0]), float(position[1]), float(position[2])) + node.getWorldPosition()

                    # All the layers but the current selected layer are rendered first
                    if self._old_current_path != self._layer_view.getCurrentPath():
                        self._current_shader = self._layer_shadow_shader
                        self._shadow = True
                        self._switching_layers = False
                    if not self._layer_view.isSimulationRunning() and self._old_current_layer != self._layer_view.getCurrentLayer():
                        self._current_shader = self._layer_shader
                        self._shadow = False
                        self._switching_layers = True

                    if self._compatibility_mode:
                        self._renderCompatibility(node, layer_data, current_layer, current_path)
                    else:
                        self._renderLayers(node, layer_data, current_layer, current_path)

                    self._old_current_layer = self._layer_view.getCurrentLayer()
                    self._old_current_path = self._layer_view.getCurrentPath()

                if self._compatibility_mode:
                    self._renderCompatibilityTopLayers(node)

        # The nozzle is drawn when once we know the correct position of the head,
        # but the user is not using the layer slider, and the compatibility mode is not enabled
        if not self._switching_layers and not self._compatibility_mode and self._layer_view.getActivity() and nozzle_node is not None:
            if head_position is not None:
                nozzle_node.setPosition(head_position)
                nozzle_batch = RenderBatch(self._nozzle_shader, type = RenderBatch.RenderType.Transparent)
                nozzle_batch.addItem(nozzle_node.getWorldTransformation(), mesh = nozzle_node.getMeshData())
                nozzle_batch.render(self._scene.getActiveCamera())

        if len(disabled_batch.items) > 0:
            disabled_batch.render(self._scene.getActiveCamera())

        # Render toolhandles on top of the layerview
        if len(tool_handle_batch.items) > 0:
            tool_handle_batch.render(self._scene.getActiveCamera())

        self.release()

    def _renderCompatibility(self, node: SceneNode, layer_data: LayerData, current_layer: int, current_path: float) -> None:
        """Render the layers with the line mesh of the compatibility mode, the current layer until the head."""
        if self._compatibility_offsets is None or self._compatibility_offsets.layer_data is not layer_data:
            counts = layer_data.getCompatibilityElementCounts()
            offsets = numpy.concatenate(([0], numpy.cumsum(list(counts.values())))).astype(numpy.int64)
            self._compatibility_offsets = _CompatibilityElementOffsets(layer_data, list(counts.keys()), offsets)

        layers, offsets = self._compatibility_offsets.layers, self._compatibility_offsets.offsets
        start = int(offsets[bisect.bisect_left(layers, self._layer_view.getMinimumLayer())])
        end = int(offsets[bisect.bisect_left(layers, current_layer)])

        # The last segment can be partial, it is shown entirely
        current_layer_end = end + min(int(math.ceil(current_path)) * 2, int(layer_data.getLayerSegmentCount(current_layer)) * 2)

        mesh = layer_data.getCompatibilityMeshData()
        layers_batch = RenderBatch(self._current_shader, type = RenderBatch.RenderType.Solid, mode = RenderBatch.RenderMode.Lines, range = (start, end), backface_cull = True)
        layers_batch.addItem(node.getWorldTransformation(), mesh)
        layers_batch.render(self._scene.getActiveCamera())

        current_layer_batch = RenderBatch(self._layer_shader, type = RenderBatch.RenderType.Solid, mode = RenderBatch.RenderMode.Lines, range = (end, current_layer_end))
        current_layer_batch.addItem(node.getWorldTransformation(), mesh)
        current_layer_batch.render(self._scene.getActiveCamera())

    def _renderCompatibilityTopLayers(self, node: SceneNode) -> None:
        """Render the meshes of the top layers and of the travel moves of the current layer in the compatibility mode: they have their own colors."""
        batch = RenderBatch(self._top_layers_shader, type = RenderBatch.RenderType.Solid)

        if self._layer_view.getCurrentLayerMesh():
            batch.addItem(node.getWorldTransformation(), self._layer_view.getCurrentLayerMesh())

        if self._layer_view.getCurrentLayerJumps():
            batch.addItem(node.getWorldTransformation(), self._layer_view.getCurrentLayerJumps())

        if len(batch.items) > 0:
            batch.render(self._scene.getActiveCamera())

    def _getGpuData(self, layer_data: LayerData) -> LayerGpuData:
        """The data of the layer data in the GPU, uploaded the first time and replacing the one of the previous layer data."""
        if self._gpu_layer_data is not layer_data:
            if self._gpu_data is not None:
                self._gpu_data.destroy()

            self._gpu_data = LayerGpuData(layer_data)
            self._gpu_layer_data = layer_data

        return self._gpu_data

    def _renderLayers(self, node: SceneNode, layer_data: LayerData, current_layer: int, current_path: float) -> None:
        """Render the layers with the 3D view: the ones from the minimum layer to the current one, until the head."""
        gpu_data = self._getGpuData(layer_data)
        if gpu_data.entry_count == 0:
            return

        colors = numpy.ones((16, 4), dtype = numpy.float32)
        material_colors = layer_data.material_colors[:16]
        colors[:len(material_colors)] = material_colors

        for shader in self._shaders:
            shader.setUniformValueArray("u_extruder_colors", colors.tolist())
            gpu_data.bind(shader)

        # The lower layers are drawn as a shadow if needed
        entry_range = self._getEntryRange(layer_data, current_layer, current_path)
        shadow_last = entry_range.lower_layers_last if self._shadow else -1

        self._renderRange(node, gpu_data, entry_range.first, entry_range.last, entry_range.partial_entry, entry_range.partial_ratio, shadow_last)

    def _getEntryRange(self, layer_data: LayerData, current_layer: int, current_path: float) -> _EntryRange:
        """The entries that are drawn: the layers are one after the other in the entries, so the layers below the current one (from the
        minimum layer) and the current layer until the head make a single range."""
        layers = layer_data.getLayers()
        first = -1
        last = -1
        lower_layers_last = -1
        first_layer_index = bisect.bisect_left(layers, self._layer_view.getMinimumLayer())
        last_layer_index = bisect.bisect_left(layers, current_layer) - 1

        if first_layer_index <= last_layer_index:
            first = layer_data.getLayerEntryRange(layers[first_layer_index])[0]
            last = layer_data.getLayerEntryRange(layers[last_layer_index])[1] - 1
            lower_layers_last = last

        partial_entry = -1
        partial_ratio = 1.0
        if layer_data.hasLayer(current_layer):
            current_first = layer_data.getLayerEntryRange(current_layer)[0]

            if first < 0:
                first = current_first

            segment_count = layer_data.getLayerSegmentCount(current_layer)
            done = int(math.floor(current_path))
            ratio = current_path - done

            if done >= segment_count:
                done, ratio = segment_count, 0.0

            if ratio > self.PartialSegmentThreshold:
                partial_entry = layer_data.getSegmentEntry(current_layer, done)
                partial_ratio = ratio
                last = partial_entry
            elif done > 0:
                last = layer_data.getSegmentEntry(current_layer, done - 1)
            else:
                last = current_first - 1  # Nothing of the current layer

        return _EntryRange(first, last, partial_entry, partial_ratio, lower_layers_last)

    def _renderRange(self, node: SceneNode, gpu_data: LayerGpuData, first: int, last: int, partial_entry: int, partial_ratio: float, shadow_last: int) -> None:
        """Draw the entries from first to last (both included), the segment of the partial entry being drawn only until the ratio of its length.

        The entries up to shadow_last are drawn as a shadow."""
        last = min(last, gpu_data.entry_count - 1)
        if first < 0 or last < first:
            return

        for shader in self._shaders:
            shader.setUniformValue("u_first_entry", first)
            shader.setUniformValue("u_last_entry", last)
            shader.setUniformValue("u_partial_entry", partial_entry)
            shader.setUniformValue("u_partial_ratio", partial_ratio)
            shader.setUniformValue("u_shadow_last_entry", shadow_last)

        transformation = node.getWorldTransformation()
        camera = self._scene.getActiveCamera()
        batch = RenderBatch(self._tube_shader, type = RenderBatch.RenderType.Solid, mode = RenderBatch.RenderMode.TriangleStrip, backface_cull = True)
        batch.addProceduralItem(transformation, LayerGpuData.TubeVertexCount * (last - first + 1), first_vertex = LayerGpuData.TubeVertexCount * first)
        batch.render(camera)

        joint_start = int(numpy.searchsorted(gpu_data.joint_entries, first, side = "left"))
        joint_end = int(numpy.searchsorted(gpu_data.joint_entries, last, side = "left"))

        if joint_end > joint_start:
            self._joint_shader.setUniformValue("u_instance_offset", joint_start)
            batch = RenderBatch(self._joint_shader, type = RenderBatch.RenderType.Solid, mode = RenderBatch.RenderMode.TriangleFan, backface_cull = True)
            batch.addProceduralItem(transformation, LayerGpuData.JointVertexCount, instance_count = joint_end - joint_start)
            batch.render(camera)

        tip_start = int(numpy.searchsorted(gpu_data.tip_entries, first * 2, side = "left"))
        tip_end = int(numpy.searchsorted(gpu_data.tip_entries, last * 2 + 2, side = "left"))
        self._tip_shader.setUniformValue("u_instance_offset", tip_start)
        self._tip_shader.setUniformValue("u_static_tips", tip_end - tip_start)

        batch = RenderBatch(self._tip_shader, type = RenderBatch.RenderType.Solid, mode = RenderBatch.RenderMode.Triangles, backface_cull = True)
        batch.addProceduralItem(transformation, LayerGpuData.TipVertexCount, instance_count = tip_end - tip_start + 2)  # Two more for the ends of the range
        batch.render(camera)

        start_start = int(numpy.searchsorted(gpu_data.start_entries, first, side = "left"))
        start_end = int(numpy.searchsorted(gpu_data.start_entries, last, side = "right"))

        if start_end > start_start:
            self._start_shader.setUniformValue("u_instance_offset", start_start)
            batch = RenderBatch(self._start_shader, type = RenderBatch.RenderType.Solid, mode = RenderBatch.RenderMode.TriangleStrip, backface_cull = True)
            batch.addProceduralItem(transformation, LayerGpuData.StartVertexCount, instance_count = start_end - start_start)
            batch.render(camera)

    def _onSceneChanged(self, changed_object: SceneNode):
        if changed_object.callDecoration("getLayerData"):  # Any layer data has changed.
            self._switching_layers = True
            self._shadow = False
            self._old_current_layer = 0
            self._old_current_path = 0.0

        if ((self._gpu_data is not None or self._compatibility_offsets is not None) and
                not any(node.callDecoration("getLayerData") for node in DepthFirstIterator(self._scene.getRoot()))):
            # Layer data has been removed, drop the associated gpu data
            if self._gpu_data is not None:
                OpenGL.getInstance().activateContext()  # The textures can only be destroyed with the context current
                self._gpu_data.destroy()

            self._gpu_data = None
            self._gpu_layer_data = None
            self._compatibility_offsets = None
