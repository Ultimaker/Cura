# Copyright (c) 2020 Ultimaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.

import math
import numpy
from pynest2d import Point, Box, Item, NfpConfig, nest
from typing import Dict, Iterator, List, TYPE_CHECKING, Optional, Tuple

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

if TYPE_CHECKING:
    from UM.Scene.SceneNode import SceneNode
    from cura.BuildVolume import BuildVolume


class Nest2DArrange(Arranger):
    _spacing = 1.5  # mm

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
        original = self._findNodePlacement()
        nodes = self._nodes_to_arrange
        if not nodes:
            return original
        # Multiply shares the mesh between copies. Never rearrange around fixed objects here.
        mesh = nodes[0].getMeshData()
        copies = not self._fixed_nodes and len(nodes) > 1 and mesh is not None and all(node.getMeshData() is mesh for node in nodes)
        complete = original[0] and all(item.binId() == 0 for item in original[1])
        if complete and not copies:
            return original

        head = nodes[0].callDecoration("getSequentialPrintHead")
        if head is None or not head.isValid():
            return original
        # PlatformPhysics would push the models apart again using the larger head hulls.
        if Application.getInstance().getPreferences().getValue("physics/automatic_push_free"):
            return original

        # libnest2d accepts one polygon per item. Share one head clearance between
        # neighbouring printing areas, keeping the full adhesion margin on each.
        # Include the reflected head so either print order is safe for an offset nozzle.
        half_head = head.getPoints() * 0.5
        clearance = Polygon(numpy.concatenate((half_head, -half_head))).getConvexHull()
        printing_areas = {}
        for node in self._nodes_to_arrange + (self._fixed_nodes or []):
            if node.callDecoration("getSequentialPrintHead") != head:
                return original
            area = node.callDecoration("getPrintingArea")
            if area is None or not area.isValid():
                return original
            printing_areas[node] = area

        items = original[1] if complete else self._findSequentialPlacement(printing_areas, clearance)
        if items is not None:
            if copies:
                self._centerCopies(items, printing_areas, clearance)
            return True, items
        if self._lock_rotation:
            return original

        # Only try rotations after the current orientations have failed. Keep the
        # head aligned with the machine, even when each model needs a different turn.
        for horizontal in (False, True):
            areas = printing_areas.copy()
            rotations = {}
            for node in self._nodes_to_arrange:
                aligned = node.callDecoration("getAlignedPrintingArea", horizontal)
                if aligned is not None:
                    rotations[node], areas[node] = aligned
            if not rotations:
                continue
            items = self._findSequentialPlacement(areas, clearance, rotations)
            if items is not None:
                if copies:
                    self._centerCopies(items, areas, clearance, rotations)
                return True, items
        return original

    def _centerCopies(self, items: List[Item], printing_areas: Dict["SceneNode", Polygon], clearance: Polygon,
                      rotations: Optional[Dict["SceneNode", float]] = None) -> None:
        """Prefer centered rows only if they can replace a complete placement."""
        areas = [printing_areas[node] for node in self._nodes_to_arrange]
        boxes = [area.getBoundingBox() for area in areas]
        sizes = numpy.array([(box.width, box.height) for box in boxes])
        # ConvexHullDecorator rounds world coordinates to 0.1 mm. Translated copies
        # can differ by one rounding step, so always use the larger dimensions.
        size = sizes.max(axis = 0)
        if len(items) != len(boxes) or not numpy.allclose(sizes, size, atol = 0.1):
            return

        margin = clearance.getBoundingBox()
        dx, dy = size + (margin.width, margin.height) + self._spacing
        centers = numpy.array([((box.left + box.right) / 2, (box.bottom + box.top) / 2) for box in boxes])
        for positions in self._copyPositions(areas, centers, clearance, dx, dy):
            offsets = [Point(round(x), round(y)) for x, y in (positions - centers) * self._factor]
            if self._withinPrintRange(printing_areas, offsets):
                break
        else:
            return
        # Leave the original items untouched until every target has been checked.
        for node, item, offset in zip(self._nodes_to_arrange, items, offsets):
            angle = rotations.get(node, 0.0) if rotations else 0.0
            item.rotate(angle - item.rotation())
            item.translate(Point(offset.x() - item.translation().x(), offset.y() - item.translation().y()))

    def _copyPositions(self, areas: List[Polygon], centers: numpy.ndarray, clearance: Polygon,
                       dx: float, dy: float) -> Iterator[numpy.ndarray]:
        count = len(areas)
        # Slanted parts can sit closer across their long edges. Project the prints
        # and head separately so this does not require turning the models.
        points = areas[0].getPoints()
        edges = numpy.roll(points, -1, axis = 0) - points
        x, y = edges[numpy.argmax(numpy.sum(edges ** 2, axis = 1))]
        if x and y:
            normal = numpy.array([-y, x]) / math.hypot(x, y)
            # Independent copies print in reverse scene order. Approach the next
            # part from its low X/Y corner (machine Y is negative scene Z).
            if normal[0] > normal[1]:
                normal = -normal
            low, high = numpy.array([area.project(normal) for area in areas]).T
            step = max(high - low) + numpy.ptp(clearance.getPoints() @ normal) + self._spacing
            if step < min(dx, dy):
                # The projected center of an asymmetric part can be off its box center.
                shift = (low + high) / 2 - centers @ normal
                distances = numpy.arange(count) * step - shift
                distances -= (distances[0] + distances[-1]) / 2
                yield distances[:, None] * normal

        # Follow adjacent copies along the shorter pitch and reverse every other
        # row to avoid crossing the plate at each row change.
        across, between = sorted((dx, dy))
        columns = min(range(1, count + 1), key = lambda c: max(c * across, math.ceil(count / c) * between))
        rows = math.ceil(count / columns)
        positions = []
        for index in range(count):
            row, col = divmod(index, columns)
            row_size = min(columns, count - row * columns)
            u = (col - (row_size - 1) / 2) * across
            v = (row - (rows - 1) / 2) * between
            if row % 2:
                u = -u
            positions.append((-u, v) if dx <= dy else (-v, u))
        yield numpy.array(positions)

    def _findSequentialPlacement(self, printing_areas: Dict["SceneNode", Polygon], clearance: Polygon,
                                 rotations: Optional[Dict["SceneNode", float]] = None) -> Optional[List[Item]]:
        hulls = {node: area.getMinkowskiHull(clearance) for node, area in printing_areas.items()}
        # The head can overhang the plate. Compensate for the margin on both sides
        # of each hull in the nesting box, leaving the printable area unchanged.
        margin = clearance.getBoundingBox()
        success, items = self._findNodePlacement(hulls, (margin.width, margin.height), rotations)
        if not success or len(items) != len(self._nodes_to_arrange) or any(item.binId() != 0 for item in items):
            return None
        if not self._withinPrintRange(printing_areas, [item.translation() for item in items]):
            return None
        return items

    def _withinPrintRange(self, printing_areas: Dict["SceneNode", Polygon], offsets: List[Point]) -> bool:
        # Nesting clips exclusions to the bed. Check the actual printing areas against
        # the unmodified limits, including the unreachable edges for this nozzle.
        disallowed = self._build_volume.getDisallowedAreas()
        limits = numpy.array([self._build_volume.getWidth(), self._build_volume.getDepth()]) / 2 - self._build_volume.getEdgeDisallowedSize()
        for node, offset in zip(self._nodes_to_arrange, offsets):
            placed = printing_areas[node].translate(offset.x() / self._factor, offset.y() / self._factor)
            if numpy.any(numpy.abs(placed.getPoints()) > limits) or any(placed.intersectsPolygon(area) for area in disallowed):
                return False
        return True

    def _findNodePlacement(self, hulls: Optional[Dict["SceneNode", Polygon]] = None,
                           extra_space: Tuple[float, float] = (0, 0),
                           rotations: Optional[Dict["SceneNode", float]] = None) -> Tuple[bool, List[Item]]:
        spacing = int(self._spacing * self._factor)

        edge_disallowed_size = self._build_volume.getEdgeDisallowedSize()
        machine_width = self._build_volume.getWidth() - (edge_disallowed_size * 2)
        machine_depth = self._build_volume.getDepth() - (edge_disallowed_size * 2)
        build_plate_bounding_box = Box(int((machine_width + extra_space[0]) * self._factor),
                                       int((machine_depth + extra_space[1]) * self._factor))

        # Use a tiny margin for the build_plate_polygon (the nesting doesn't like overlapping disallowed areas)
        half_machine_width = 0.5 * machine_width - 1
        half_machine_depth = 0.5 * machine_depth - 1
        build_plate_polygon = Polygon(numpy.array([
            [half_machine_width, -half_machine_depth],
            [-half_machine_width, -half_machine_depth],
            [-half_machine_width, half_machine_depth],
            [half_machine_width, half_machine_depth]
        ], numpy.float32))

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
            hull_polygon = hulls[node] if hulls is not None else node.callDecoration("getConvexHull")
            if not hull_polygon or hull_polygon.getPoints is None:
                Logger.log("w", "Object {} cannot be arranged because it has no convex hull.".format(node.getName()))
                continue

            points = hull_polygon.getPoints()
            angle = rotations.get(node, 0.0) if rotations else 0.0
            if angle:
                # The hull already includes the turn. Express it in the item's
                # original coordinates so libnest2d can report the full transform.
                c, s = math.cos(angle), math.sin(angle)
                points = points @ numpy.array([[c, -s], [s, c]])
            for polygon in _convert_points(points):
                polygons_nodes_to_arrange.append((polygon, angle))

        polygons_disallowed_areas = []
        for area in self._build_volume.getDisallowedAreas():
            # Clip the disallowed areas so that they don't overlap the bounding box (The arranger chokes otherwise)
            clipped_area = area.intersectionConvexHulls(build_plate_polygon)

            polygons_disallowed_areas += _convert_points(clipped_area.getPoints())

        polygons_fixed_nodes = []
        if self._fixed_nodes is None:
            self._fixed_nodes = []
        for node in self._fixed_nodes:
            hull_polygon = hulls[node] if hulls is not None else node.callDecoration("getConvexHull")

            if hull_polygon is not None:
                polygons_fixed_nodes += _convert_points(hull_polygon.getPoints())

        strategies = [NfpConfig.Alignment.CENTER,
                      NfpConfig.Alignment.BOTTOM_LEFT,
                      NfpConfig.Alignment.BOTTOM_RIGHT,
                      NfpConfig.Alignment.TOP_LEFT,
                      NfpConfig.Alignment.TOP_RIGHT]
        found_solution_for_all = False
        while not found_solution_for_all and len(strategies) > 0:

            # Add all the items we want to arrange
            node_items = []
            for polygon, angle in polygons_nodes_to_arrange:
                item = Item(polygon)
                if angle:
                    item.rotate(angle)
                node_items.append(item)

            for polygon in polygons_disallowed_areas:
                disallowed_area = Item(polygon)
                disallowed_area.markAsDisallowedAreaInBin(0)
                node_items.append(disallowed_area)

            for polygon in polygons_fixed_nodes:
                item = Item(polygon)
                item.markAsFixedInBin(0)
                node_items.append(item)

            config = NfpConfig()
            config.accuracy = 1.0
            config.alignment = NfpConfig.Alignment.DONT_ALIGN
            # Only recenter the layout when there are no stationary obstacles.
            if hulls is not None and not polygons_disallowed_areas and not polygons_fixed_nodes:
                config.alignment = NfpConfig.Alignment.CENTER
            config.starting_point = strategies[0]
            strategies = strategies[1:]

            # The head stays aligned with the printer axes when a model rotates.
            if self._lock_rotation or hulls is not None:
                config.rotations = [0.0]

            num_bins = nest(node_items, build_plate_bounding_box, spacing, config)

            # Strip the fixed items (previously placed) and the disallowed areas from the results again.
            node_items = list(filter(lambda item: not item.isFixed(), node_items))

            found_solution_for_all = num_bins == 1

        return found_solution_for_all, node_items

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
