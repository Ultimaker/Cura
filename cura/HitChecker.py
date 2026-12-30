from typing import Dict, List, Optional, Tuple
from UM.Math.Polygon import Polygon
from cura.Scene.CuraSceneNode import CuraSceneNode

_EMPTY_BOUNDS: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)


class HitChecker:
    """Checks if nodes can be printed without causing any collisions and interference"""

    def __init__(self, nodes: List[CuraSceneNode]) -> None:
        self._hit_map = self._buildHitMap(nodes)
        self._scores = {node: sum(row.values()) for node, row in self._hit_map.items()}

    def anyTwoNodesBlockEachOther(self, nodes: List[CuraSceneNode]) -> bool:
        """Returns True if any 2 nodes block each other"""
        hit_map = self._hit_map
        num_nodes = len(nodes)
        for i in range(num_nodes):
            a = nodes[i]
            row_a = hit_map[a]
            for j in range(i + 1, num_nodes):
                b = nodes[j]
                if row_a[b] and hit_map[b][a]:
                    return True
        return False

    def canPrintBefore(self, node: CuraSceneNode, other_nodes: List[CuraSceneNode]) -> bool:
        """Returns True if node doesn't block other_nodes and can be printed before them"""
        row = self._hit_map[node]
        return all(not row[other_node] for other_node in other_nodes)

    def canPrintAfter(self, node: CuraSceneNode, other_nodes: List[CuraSceneNode]) -> bool:
        """Returns True if node doesn't hit other nodes and can be printed after them"""
        hit_map = self._hit_map
        return all(not hit_map[other_node][node] for other_node in other_nodes)

    def getNodeScore(self, node: CuraSceneNode) -> int:
        """Return the number of other objects blocked by ``node``."""
        return self._scores[node]

    def calculateScore(self, a: CuraSceneNode, b: CuraSceneNode) -> int:
        """Calculate score simply sums the number of other objects it 'blocks'

        :param a: node
        :param b: node
        :return: sum of the number of other objects
        """
        return self._scores[a] - self._scores[b]

    def canPrintNodesInProvidedOrder(self, ordered_nodes: List[CuraSceneNode]) -> bool:
        """Returns True If nodes don't have any hits in provided order"""
        hit_map = self._hit_map
        num_nodes = len(ordered_nodes)
        for i in range(num_nodes):
            row_i = hit_map[ordered_nodes[i]]
            for j in range(i + 1, num_nodes):
                if row_i[ordered_nodes[j]]:
                    return False
        return True

    @staticmethod
    def _polygonBounds(poly: object) -> Optional[Tuple[float, float, float, float]]:
        if not isinstance(poly, Polygon):
            return None
        points = poly.getPoints()
        if points is None or len(points) < 3:
            return _EMPTY_BOUNDS
        return (
            float(points[:, 0].min()),
            float(points[:, 0].max()),
            float(points[:, 1].min()),
            float(points[:, 1].max()),
        )

    @staticmethod
    def _polygonsIntersect(
        poly_a: Polygon,
        bounds_a: Optional[Tuple[float, float, float, float]],
        poly_b: Polygon,
        bounds_b: Optional[Tuple[float, float, float, float]],
    ) -> bool:
        if bounds_a is _EMPTY_BOUNDS or bounds_b is _EMPTY_BOUNDS:
            return False
        if bounds_a is not None and bounds_b is not None:
            if bounds_a[1] < bounds_b[0] or bounds_b[1] < bounds_a[0] or bounds_a[3] < bounds_b[2] or bounds_b[3] < bounds_a[2]:
                return False
        return bool(poly_a.intersectsPolygon(poly_b))

    @staticmethod
    def _buildHitMap(nodes: List[CuraSceneNode]) -> Dict[CuraSceneNode, Dict[CuraSceneNode, bool]]:
        """Pre-computes all hits between all objects

        :nodes: nodes that need to be checked for collisions
        :return: dictionary where hit_map[node1][node2] is False if node1 can be printed before node2
        """
        num_nodes = len(nodes)
        hit_map = {node: {other: False for other in nodes} for node in nodes}
        if num_nodes < 2:
            return hit_map

        boundaries = []
        boundary_bounds = []
        heads = []
        head_bounds = []
        adhesions = []
        adhesion_bounds = []

        for node in nodes:
            boundary = node.callDecoration("getConvexHullBoundary")
            head = node.callDecoration("getConvexHullHeadFull")
            adhesion = node.callDecoration("getAdhesionArea")
            boundaries.append(boundary)
            boundary_bounds.append(HitChecker._polygonBounds(boundary))
            heads.append(head)
            head_bounds.append(HitChecker._polygonBounds(head))
            adhesions.append(adhesion)
            adhesion_bounds.append(HitChecker._polygonBounds(adhesion))

        polygons_intersect = HitChecker._polygonsIntersect
        for i in range(num_nodes):
            node_i = nodes[i]
            row_i = hit_map[node_i]
            b_i = boundaries[i]
            bb_i = boundary_bounds[i]
            h_i = heads[i]
            hb_i = head_bounds[i]
            a_i = adhesions[i]
            ab_i = adhesion_bounds[i]
            for j in range(i + 1, num_nodes):
                node_j = nodes[j]
                if node_i == node_j:
                    continue
                hit_ij = polygons_intersect(b_i, bb_i, heads[j], head_bounds[j])
                hit_ji = polygons_intersect(boundaries[j], boundary_bounds[j], h_i, hb_i)
                if not (hit_ij and hit_ji):
                    if polygons_intersect(a_i, ab_i, adhesions[j], adhesion_bounds[j]):
                        hit_ij = True
                        hit_ji = True
                if hit_ij:
                    row_i[node_j] = True
                if hit_ji:
                    hit_map[node_j][node_i] = True

        return hit_map

    @staticmethod
    def _checkHit(a: CuraSceneNode, b: CuraSceneNode) -> bool:
        """Checks if a can be printed before b

        :param a: node
        :param b: node
        :return: False if a can be printed before b
        """

        if a == b:
            return False

        a_hit_hull = a.callDecoration("getConvexHullBoundary")
        b_hit_hull = b.callDecoration("getConvexHullHeadFull")
        overlap = a_hit_hull.intersectsPolygon(b_hit_hull)

        if overlap:
            return True

        # Adhesion areas must never overlap, regardless of printing order
        # This would cause over-extrusion
        a_hit_hull = a.callDecoration("getAdhesionArea")
        b_hit_hull = b.callDecoration("getAdhesionArea")
        overlap = a_hit_hull.intersectsPolygon(b_hit_hull)

        if overlap:
            return True
        else:
            return False
