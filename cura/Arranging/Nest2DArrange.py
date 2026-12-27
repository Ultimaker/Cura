# Copyright (c) 2020 Ultimaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.

import numpy
from pynest2d import Point, Box, Item, NfpConfig, nest
from typing import List, TYPE_CHECKING, Optional, Tuple

from UM.Application import Application
from UM.Decorators import deprecated
from UM.Logger import Logger
from UM.Math.Matrix import Matrix
from UM.Math.Polygon import Polygon
from UM.Math.Quaternion import Quaternion
from UM.Math.Vector import Vector
from UM.Operations.AddSceneNodeOperation import AddSceneNodeOperation
from UM.Operations.GroupedOperation import GroupedOperation
from UM.Operations.RotateOperation import RotateOperation
from UM.Operations.TranslateOperation import TranslateOperation
from cura.Arranging.Arranger import Arranger
from cura.Arranging.ConcaveNesting import nestConcave

if TYPE_CHECKING:
    from UM.Scene.SceneNode import SceneNode
    from cura.BuildVolume import BuildVolume


class Nest2DArrange(Arranger):
    def __init__(self,
                 nodes_to_arrange: List["SceneNode"],
                 build_volume: "BuildVolume",
                 fixed_nodes: Optional[List["SceneNode"]] = None,
                 *,
                 factor: int = 10000,
                 lock_rotation: bool = False):
        """
        :param nodes_to_arrange: The list of nodes that need to be moved.
        :param build_volume: The build volume that we want to place the nodes in. It gets size & disallowed areas from this.
        :param fixed_nodes: List of nods that should not be moved, but should be used when deciding where the others nodes
                            are placed.
        :param factor: The library that we use is int based. This factor defines how accuracte we want it to be.
        :param lock_rotation: If set to true the orientation of the object will remain the same
        """
        super().__init__()
        self._nodes_to_arrange = nodes_to_arrange
        self._build_volume = build_volume
        self._fixed_nodes = fixed_nodes
        self._factor = factor
        self._lock_rotation = lock_rotation

    def findNodePlacement(self) -> Tuple[bool, List[Item]]:
        spacing = int(1.5 * self._factor)  # 1.5mm spacing.

        edge_disallowed_size = self._build_volume.getEdgeDisallowedSize()
        machine_width = self._build_volume.getWidth() - (edge_disallowed_size * 2)
        machine_depth = self._build_volume.getDepth() - (edge_disallowed_size * 2)
        build_plate_bounding_box = Box(int(machine_width * self._factor), int(machine_depth * self._factor))

        # Clip 1 mm inside the usable plate to avoid overlapping disallowed areas in libnest2d.
        corners = numpy.array([[1, -1], [-1, -1], [-1, 1], [1, 1]], numpy.float32)
        half_size = numpy.array([machine_width, machine_depth], numpy.float32) / 2
        build_plate_polygon = Polygon(corners * (half_size - 1))

        def _convert_points(points):
            if points is not None and len(points) > 2:  # numpy array has to be explicitly checked against None
                converted_points = []
                for point in points:
                    converted_points.append(Point(int(point[0] * self._factor), int(point[1] * self._factor)))
                return [converted_points]
            else:
                return []

        polygons_nodes_to_arrange = []
        for node in self._nodes_to_arrange:
            hull_polygon = node.callDecoration("getConvexHull")
            if not hull_polygon or hull_polygon.getPoints is None:
                Logger.log("w", "Object {} cannot be arranged because it has no convex hull.".format(node.getName()))
                continue

            polygons_nodes_to_arrange += _convert_points(hull_polygon.getPoints())

        polygons_disallowed_areas = []
        disallowed_areas = self._build_volume.getDisallowedAreas()
        for area in disallowed_areas:
            # Clip the disallowed areas so that they don't overlap the bounding box (The arranger chokes otherwise)
            clipped_area = area.intersectionConvexHulls(build_plate_polygon)

            polygons_disallowed_areas += _convert_points(clipped_area.getPoints())

        polygons_fixed_nodes = []
        if self._fixed_nodes is None:
            self._fixed_nodes = []
        for node in self._fixed_nodes:
            hull_polygon = node.callDecoration("getConvexHull")

            if hull_polygon is not None:
                polygons_fixed_nodes += _convert_points(hull_polygon.getPoints())

        def try_placement(config: NfpConfig, angles: Optional[List[float]] = None) -> Tuple[bool, List[Item]]:
            # Add all the items we want to arrange
            node_items = []
            for polygon in polygons_nodes_to_arrange:
                node_items.append(Item(polygon))

            for polygon in polygons_disallowed_areas:
                disallowed_area = Item(polygon)
                disallowed_area.markAsDisallowedAreaInBin(0)
                node_items.append(disallowed_area)

            for polygon in polygons_fixed_nodes:
                item = Item(polygon)
                item.markAsFixedInBin(0)
                node_items.append(item)

            if angles:
                for item, angle in zip(node_items, angles):
                    item.rotate(angle)

            num_bins = nest(node_items, build_plate_bounding_box, spacing, config)

            # Strip the fixed items (previously placed) and the disallowed areas from the results again.
            node_items = list(filter(lambda item: not item.isFixed(), node_items))

            return num_bins == 1, node_items

        strategies = [NfpConfig.Alignment.CENTER,
                      NfpConfig.Alignment.BOTTOM_LEFT,
                      NfpConfig.Alignment.BOTTOM_RIGHT,
                      NfpConfig.Alignment.TOP_LEFT,
                      NfpConfig.Alignment.TOP_RIGHT]
        found_solution_for_all = False
        while not found_solution_for_all and len(strategies) > 0:

            config = NfpConfig()
            config.accuracy = 1.0
            config.alignment = NfpConfig.Alignment.DONT_ALIGN
            config.starting_point = strategies[0]
            strategies = strategies[1:]

            if self._lock_rotation:
                config.rotations = [0.0]

            found_solution_for_all, node_items = try_placement(config)

        if self._fixed_nodes or len(node_items) < 2 or len(node_items) != len(self._nodes_to_arrange):
            return found_solution_for_all, node_items

        stack = Application.getInstance().getGlobalContainerStack()
        if stack is None or stack.getProperty("print_sequence", "value") != "all_at_once":
            return found_solution_for_all, node_items

        if found_solution_for_all:
            if all(item.binId() == 0 for item in node_items):
                self._centerPlacement(node_items, disallowed_areas)
            return True, node_items

        # DONT_ALIGN can pin the first item in the way of its neighbours. CENTER
        # shifts the entire layout, so the plate must be free of obstacles, even
        # narrow nozzle exclusions that were clipped away above.
        usable_plate = Polygon(corners * half_size)
        if polygons_disallowed_areas or any(usable_plate.intersectsPolygon(area) for area in disallowed_areas):
            return False, node_items

        config.starting_point = NfpConfig.Alignment.CENTER
        config.alignment = NfpConfig.Alignment.CENTER
        success, centered = try_placement(config)
        # A single bin may still omit an oversized item (bin ID -1).
        if success and all(item.binId() == 0 for item in centered):
            return True, centered

        if not self._lock_rotation:
            # Try one alignment per part instead of searching many angles.
            angles = [node.callDecoration("getArrangeRotation") or 0.0 for node in self._nodes_to_arrange]
            if any(angles):
                success, aligned = try_placement(config, angles)
                if success and all(item.binId() == 0 for item in aligned):
                    return True, aligned

        # PlatformPhysics would separate interlocking parts by their convex hulls.
        if not Application.getInstance().getPreferences().getValue("physics/automatic_push_free"):
            size = numpy.array([machine_width, machine_depth]) * self._factor
            interlocked = nestConcave(self._nodes_to_arrange, size.astype(int), self._factor, spacing, self._lock_rotation)
            if interlocked:
                return True, interlocked

        return False, node_items

    def _centerPlacement(self, items: List[Item], disallowed_areas: List[Polygon]) -> None:
        # Translate only the movable models, never the fixed exclusions. If the
        # centered box crosses one of them, keep the original valid placement.
        boxes = [item.boundingBox() for item in items]
        left = min(box.minCorner().x() for box in boxes)
        right = max(box.maxCorner().x() for box in boxes)
        bottom = min(box.minCorner().y() for box in boxes)
        top = max(box.maxCorner().y() for box in boxes)
        dx, dy = -(left + right) // 2, -(bottom + top) // 2
        bounds = numpy.array([[left, bottom], [left, top], [right, top], [right, bottom]])
        centered = Polygon((bounds + (dx, dy)) / self._factor)
        if not any(centered.intersectsPolygon(area) for area in disallowed_areas):
            for item in items:
                item.translate(Point(dx, dy))

    def createGroupOperationForArrange(self, add_new_nodes_in_scene: bool = False) -> Tuple[GroupedOperation, int]:
        scene_root = Application.getInstance().getController().getScene().getRoot()
        found_solution_for_all, node_items = self.findNodePlacement()

        not_fit_count = 0
        grouped_operation = GroupedOperation()
        for node, node_item in zip(self._nodes_to_arrange, node_items):
            if add_new_nodes_in_scene:
                grouped_operation.addOperation(AddSceneNodeOperation(node, scene_root))

            if node_item.binId() == 0:
                # We found a spot for it
                rotation_matrix = Matrix()
                rotation_matrix.setByRotationAxis(node_item.rotation(), Vector(0, -1, 0))
                grouped_operation.addOperation(RotateOperation(node, Quaternion.fromMatrix(rotation_matrix)))
                grouped_operation.addOperation(
                    TranslateOperation(node, Vector(node_item.translation().x() / self._factor, 0,
                                                    node_item.translation().y() / self._factor)))
            else:
                # We didn't find a spot
                grouped_operation.addOperation(
                    TranslateOperation(node, Vector(200, node.getWorldPosition().y, -not_fit_count * 20), set_position = True))
                not_fit_count += 1

        return grouped_operation, not_fit_count


@deprecated("Use the Nest2DArrange class instead")
def findNodePlacement(nodes_to_arrange: List["SceneNode"], build_volume: "BuildVolume",
                      fixed_nodes: Optional[List["SceneNode"]] = None, factor=10000) -> Tuple[bool, List[Item]]:
    arranger = Nest2DArrange(nodes_to_arrange, build_volume, fixed_nodes, factor=factor)
    return arranger.findNodePlacement()


@deprecated("Use the Nest2DArrange class instead")
def createGroupOperationForArrange(nodes_to_arrange: List["SceneNode"],
                                   build_volume: "BuildVolume",
                                   fixed_nodes: Optional[List["SceneNode"]] = None,
                                   factor=10000,
                                   add_new_nodes_in_scene: bool = False) -> Tuple[GroupedOperation, int]:
    arranger = Nest2DArrange(nodes_to_arrange, build_volume, fixed_nodes, factor=factor)
    return arranger.createGroupOperationForArrange(add_new_nodes_in_scene=add_new_nodes_in_scene)


@deprecated("Use the Nest2DArrange class instead")
def arrange(nodes_to_arrange: List["SceneNode"],
            build_volume: "BuildVolume",
            fixed_nodes: Optional[List["SceneNode"]] = None,
            factor=10000,
            add_new_nodes_in_scene: bool = False) -> bool:
    arranger = Nest2DArrange(nodes_to_arrange, build_volume, fixed_nodes, factor=factor)
    return arranger.arrange(add_new_nodes_in_scene=add_new_nodes_in_scene)
