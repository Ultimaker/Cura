# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import math
from typing import Iterator, List, Optional, Tuple, TYPE_CHECKING

import numpy
import pyclipper
from pynest2d import Item, Point

from UM.Mesh.MeshData import transformVertices

if TYPE_CHECKING:
    from UM.Mesh.MeshData import MeshData
    from UM.Scene.SceneNode import SceneNode

# Limit the work of the triangle union and the pairwise edge products separately.
_MAX_FACES = 20_000
_MAX_OUTLINE_VERTICES = 200


def _outline(node: "SceneNode", mesh: "MeshData", factor: int) -> Optional[numpy.ndarray]:
    # Project every triangle, including overhangs. Give both sides the same
    # winding so that the top and bottom faces don't cancel in the union.
    vertices = transformVertices(mesh.getVertices(), node.getWorldTransformation())
    points = numpy.rint(vertices[:, [0, 2]] * factor).astype(numpy.int64)
    if not mesh.hasIndices() and len(points) % 3:
        return None
    faces = points[mesh.getIndices()] if mesh.hasIndices() else points.reshape(-1, 3, 2)
    clipper = pyclipper.Pyclipper()
    clipper.AddPaths([face if pyclipper.Orientation(face) else face[::-1] for face in faces.tolist()],
                     pyclipper.PT_SUBJECT, True)
    paths = clipper.Execute(pyclipper.CT_UNION, pyclipper.PFT_NONZERO)
    # Treat holes as solid and leave disconnected meshes to the convex nester.
    exteriors = [path for path in paths if pyclipper.Orientation(path)]
    return numpy.array(exteriors[0]) if len(exteriors) == 1 else None


def _positions(outline: numpy.ndarray, placed: List[numpy.ndarray], low: numpy.ndarray, high: numpy.ndarray,
               size: numpy.ndarray, spacing: int) -> Iterator[Tuple[int, int]]:
    # Both the existing group and the new part are free to move. These are
    # the translations for which their combined bounds still fit the bed.
    bottom = outline.min(axis = 0)
    x0, y0 = high - size - bottom
    x1, y1 = low + size - outline.max(axis = 0)
    if x0 >= x1 or y0 >= y1:
        return
    clipper = pyclipper.Pyclipper()
    clipper.AddPath([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], pyclipper.PT_SUBJECT, True)
    # A + (-B) is the set of translations of B that collide with A.
    # Keep its exterior filled, including any region of full containment.
    offset = pyclipper.PyclipperOffset()
    for other in placed:
        forbidden = pyclipper.MinkowskiSum(-outline, other, True)
        offset.AddPaths([path for path in forbidden if pyclipper.Orientation(path)],
                        pyclipper.JT_MITER, pyclipper.ET_CLOSEDPOLYGON)
    clipper.AddPaths(offset.Execute(spacing), pyclipper.PT_CLIP, True)
    # A flush fit can be in the middle of a free edge, far from its corners.
    flush_x, flush_y = low - bottom
    for region in clipper.Execute(pyclipper.CT_DIFFERENCE, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO):
        for i, (x, y) in enumerate(region):
            yield x, y
            px, py = region[i - 1]
            if y == py and min(x, px) < flush_x < max(x, px):
                yield int(flush_x), y
            if x == px and min(y, py) < flush_y < max(y, py):
                yield x, int(flush_y)


def nestConcave(nodes: List["SceneNode"], size: numpy.ndarray, factor: int, spacing: int,
                lock_rotation: bool) -> Optional[List[Item]]:
    """Try interlocking simple meshes after all convex placements fail."""
    try:
        meshes = [node.callDecoration("getArrangeMesh") for node in nodes]
        if any(mesh is None for mesh in meshes) or sum(mesh.getFaceCount() for mesh in meshes) > _MAX_FACES:
            return None
        outlines = []
        for node, mesh in zip(nodes, meshes):
            path = _outline(node, mesh, factor)
            if path is None:
                return None
            outlines.append(path)
        if sum(map(len, outlines)) > _MAX_OUTLINE_VERTICES:
            return None
        items = [Item([Point(int(x), int(y)) for x, y in path[::-1]]) for path in outlines]
        if all(item.isContourConvex() for item in items):
            return None

        placed = []
        low = high = numpy.zeros(2, dtype = numpy.int64)
        # Leave half the spacing on each edge as in the ordinary nester.
        # Cura rounds the final hull to tenths of a millimetre for bed checks.
        size = size - spacing
        # Allow for rounding to the integer grid during projection and offset.
        padding = spacing + math.ceil(0.01 * factor)
        # Place larger parts first. Prefer the smallest combined box, keeping
        # the original node order for the final group operation.
        for i in sorted(range(len(nodes)), key = lambda i: -pyclipper.Area(outlines[i])):
            best = None
            outline = outlines[i]
            for turn in range(1 if lock_rotation else 4):
                bottom, top = outline.min(axis = 0), outline.max(axis = 0)
                if numpy.all(top - bottom < size):
                    positions = _positions(outline, placed, low, high, size, padding) if placed else [(-bottom).tolist()]
                    for position in positions:
                        new_low = numpy.minimum(low, bottom + position)
                        new_high = numpy.maximum(high, top + position)
                        width, height = new_high - new_low
                        score = (width * height, height, width)
                        if best is None or score < best[0]:
                            best = (score, turn, position, outline + position, new_low, new_high)
                outline = outline @ numpy.array([[0, 1], [-1, 0]])
            if best is None:
                return None
            _, turn, position, path, low, high = best
            placed.append(path)
            items[i].rotate(turn * math.pi / 2)
            items[i].translate(Point(*position))
            # Record the solved position in bin 0 without re-nesting its convex hull.
            items[i].markAsFixedInBin(0)

        shift = -(low + high) // 2
        for item in items:
            item.translate(Point(int(shift[0]), int(shift[1])))
        return items
    except pyclipper.ClipperException:
        return None
