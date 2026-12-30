# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from typing import Optional

from UM.Math.Vector import Vector
from UM.Scene.SceneNode import SceneNode
from UM.Scene.SceneNodeDecorator import SceneNodeDecorator


class FilePositionDecorator(SceneNodeDecorator):
    """A decorator that stores where a model was placed by the file it was loaded from."""

    def __init__(self, file_position: Optional[Vector] = None) -> None:
        super().__init__()
        self._file_position = file_position

    def getFilePosition(self) -> Optional[Vector]:
        """The position of the model, but with the height of its lowest point, so that it stays right if the model is rotated or scaled."""
        return self._file_position

    @staticmethod
    def storeFilePosition(node: SceneNode) -> None:
        """Store the current position of a node, and of all nodes in it in case it gets ungrouped."""
        for scene_node in [node, *node.getAllChildren()]:
            bounding_box = scene_node.getBoundingBox()
            if bounding_box is not None:
                position = scene_node.getWorldPosition()
                scene_node.addDecorator(FilePositionDecorator(Vector(position.x, bounding_box.bottom, position.z)))

    def __deepcopy__(self, memo) -> "FilePositionDecorator":
        return FilePositionDecorator()  # A copy of a model has no place of its own in the file.
