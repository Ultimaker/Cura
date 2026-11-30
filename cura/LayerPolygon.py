# Copyright (c) 2019 Ultimaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.
import math
import numpy

from typing import Optional, cast, List, Tuple

from UM.Qt.Bindings.Theme import Theme
from UM.Qt.QtApplication import QtApplication
from UM.Logger import Logger



class LayerPolygon:
    NoneType = 0
    Inset0Type = 1
    InsetXType = 2
    SkinType = 3
    SupportType = 4
    SkirtType = 5
    InfillType = 6
    SupportInfillType = 7
    MoveUnretractedType = 8
    MoveRetractedType = 9
    SupportInterfaceType = 10
    PrimeTowerType = 11
    MoveWhileRetractingType = 12
    MoveWhileUnretractingType = 13
    StationaryRetractUnretract = 14
    __number_of_types = 15

    __jump_map = numpy.logical_or(numpy.logical_or(numpy.logical_or(
                                                   numpy.arange(__number_of_types) == NoneType,
                                                   numpy.arange(__number_of_types) == MoveUnretractedType),
                                                   numpy.logical_or(
                                                   numpy.arange(__number_of_types) == MoveRetractedType,
                                                   numpy.arange(__number_of_types) == MoveWhileRetractingType)),
                                                   numpy.arange(__number_of_types) == MoveWhileUnretractingType)

    def __init__(self, extruder: int, line_types: numpy.ndarray, data: numpy.ndarray,
                 line_widths: numpy.ndarray, line_thicknesses: numpy.ndarray, line_feedrates: numpy.ndarray,
                 print_attributes: Optional[numpy.ndarray] = None) -> None:
        """LayerPolygon, used in ProcessSlicedLayersJob

        :param extruder: The position of the extruder
        :param line_types: array with line_types
        :param data: new_points
        :param line_widths: array with line widths
        :param line_thicknesses: array with type as index and thickness as value
        :param line_feedrates: array with line feedrates
        :param print_attributes: array with the print attributes flags (see PrintSegmentAttributes) of each segment, e.g. overhanging or bridging. If not set, no segment has any attribute.
        """

        self._extruder = extruder
        self._types = line_types
        unknown_types = numpy.where(self._types >= self.__number_of_types, self._types, None)
        if unknown_types.any():
            # Got faulty line data from the engine.
            for idx in unknown_types:
                Logger.warning(f"Found an unknown line type at: {idx}")
                self._types[idx] = self.NoneType
        self._data = data
        self._line_widths = line_widths
        self._line_thicknesses = line_thicknesses
        self._line_feedrates = line_feedrates

        self._vertex_begin = 0
        self._vertex_end = 0
        self._index_begin = 0
        self._index_end = 0

        self._jump_mask = self.__jump_map[self._types]
        self._jump_count = numpy.sum(self._jump_mask)
        self._mesh_line_count = len(self._types) - self._jump_count
        self._vertex_count = self._mesh_line_count + numpy.sum(self._types[1:] == self._types[:-1])

        # The colors are not computed here: the line types and the print attributes are sent as is to the GPU, where
        # the shader selects the color of each segment in the palette given by getColorPalette()
        self._color_map = LayerPolygon.getColorMap()

        self._print_attributes: Optional[numpy.ndarray] = None
        if print_attributes is not None:
            self._print_attributes = numpy.zeros(len(self._types), dtype = numpy.uint32)
            segment_count = min(len(self._types), len(print_attributes))
            self._print_attributes[:segment_count] = print_attributes[:segment_count]

        # When type is used as index returns true if type == LayerPolygon.InfillType
        # or type == LayerPolygon.SkinType
        # or type == LayerPolygon.SupportInfillType
        # Should be generated in better way, not hardcoded.
        self._is_infill_or_skin_type_map = numpy.array([0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 1, 0], dtype=bool)

        self._build_cache_line_mesh_mask: Optional[numpy.ndarray] = None
        self._build_cache_needed_points: Optional[numpy.ndarray] = None

    def buildCache(self) -> None:
        # For the line mesh we do not draw Infill or Jumps. Therefore those lines are filtered out.
        self._build_cache_line_mesh_mask = numpy.ones(self._jump_mask.shape, dtype = bool)
        self._index_begin = 0
        self._index_end = cast(int, numpy.sum(self._build_cache_line_mesh_mask))

        self._build_cache_needed_points = numpy.ones((len(self._types), 2), dtype = bool)
        # Only if the type of line segment changes do we need to add an extra vertex to change colors
        self._build_cache_needed_points[1:, 0][:, numpy.newaxis] = self._types[1:] != self._types[:-1]
        # Mark points as unneeded if they are of types we don't want in the line mesh according to the calculated mask
        numpy.logical_and(self._build_cache_needed_points, self._build_cache_line_mesh_mask, self._build_cache_needed_points)

        self._vertex_begin = 0
        self._vertex_end = cast(int, numpy.sum(self._build_cache_needed_points))

    def build(self, vertex_offset: int, index_offset: int, vertices: numpy.ndarray,
              line_dimensions: numpy.ndarray, feedrates: numpy.ndarray, extruders: numpy.ndarray,
              line_types: numpy.ndarray, print_attributes: numpy.ndarray, indices: numpy.ndarray) -> None:
        """Set all the arrays provided by the function caller, representing the LayerPolygon

        The arrays are either by vertex or by indices.

        :param vertex_offset: determines where to start and end filling the arrays
        :param index_offset: determines where to start and end filling the arrays
        :param vertices: vertex numpy array to be filled
        :param line_dimensions: vertex numpy array to be filled
        :param feedrates: vertex numpy array to be filled
        :param extruders: vertex numpy array to be filled
        :param line_types: vertex numpy array to be filled
        :param print_attributes: vertex numpy array to be filled
        :param indices: index numpy array to be filled
        """

        if self._build_cache_line_mesh_mask is None or self._build_cache_needed_points is None:
            self.buildCache()

        if self._build_cache_line_mesh_mask is None or self._build_cache_needed_points is None:
            Logger.log("w", "Failed to build cache for layer polygon")
            return

        line_mesh_mask = self._build_cache_line_mesh_mask
        needed_points_list = self._build_cache_needed_points

        # Index to the points we need to represent the line mesh.
        # This is constructed by generating simple start and end points for each line.
        # For line segment n, these are points n and n+1. Row n reads [n n+1]
        # Then the indices for the points we don't need are thrown away based on the pre-calculated list.
        index_list = (numpy.arange(len(self._types)).reshape((-1, 1)) + numpy.array([[0, 1]])).reshape((-1, 1))[needed_points_list.reshape((-1, 1))]

        # The relative values of begin and end indices have already been set in buildCache, so we only need to offset them to the parents offset.
        self._vertex_begin += vertex_offset
        self._vertex_end += vertex_offset

        # Points are picked based on the index list to get the vertices needed.
        vertices[self._vertex_begin:self._vertex_end, :] = self._data[index_list, :]

        # Create an array with line widths and thicknesses for each vertex.
        line_dimensions[self._vertex_begin:self._vertex_end, 0] = numpy.tile(self._line_widths, (1, 2)).reshape((-1, 1))[needed_points_list.ravel()][:, 0]
        line_dimensions[self._vertex_begin:self._vertex_end, 1] = numpy.tile(self._line_thicknesses, (1, 2)).reshape((-1, 1))[needed_points_list.ravel()][:, 0]

        # Create an array with feedrates for each line
        feedrates[self._vertex_begin:self._vertex_end] = numpy.tile(self._line_feedrates, (1, 2)).reshape((-1, 1))[needed_points_list.ravel()][:, 0]

        extruders[self._vertex_begin:self._vertex_end] = self._extruder

        # Convert type per vertex to type per line
        line_types[self._vertex_begin:self._vertex_end] = numpy.tile(self._types, (1, 2)).reshape((-1, 1))[needed_points_list.ravel()][:, 0]


        # Same for the print attributes (they are not tiled, since they are just a flat array)
        if self._print_attributes is None:
            print_attributes[self._vertex_begin:self._vertex_end] = 0
        else:
            print_attributes[self._vertex_begin:self._vertex_end] = numpy.repeat(self._print_attributes, 2)[needed_points_list.ravel()]
        # The relative values of begin and end indices have already been set in buildCache,
        # so we only need to offset them to the parents offset.
        self._index_begin += index_offset
        self._index_end += index_offset

        indices[self._index_begin:self._index_end, :] = numpy.arange(self._index_end-self._index_begin, dtype=numpy.int32).reshape((-1, 1))
        # When the line type changes the index needs to be increased by 2.
        indices[self._index_begin:self._index_end, :] += numpy.cumsum(needed_points_list[line_mesh_mask.ravel(), 0], dtype = numpy.int32).reshape((-1, 1))
        # Each line segment goes from it's starting point p to p+1, offset by the vertex index.
        # The -1 is to compensate for the necessarily True value of needed_points_list[0,0] which causes an unwanted +1 in cumsum above.
        indices[self._index_begin:self._index_end, :] += numpy.array([self._vertex_begin - 1, self._vertex_begin])

        self._build_cache_line_mesh_mask = None
        self._build_cache_needed_points = None

    def mapLineTypeToColor(self, line_types: numpy.ndarray) -> numpy.ndarray:
        return self._color_map[line_types][0]

    def isInfillOrSkinType(self, line_types: numpy.ndarray) -> numpy.ndarray:
        return self._is_infill_or_skin_type_map[line_types]

    def lineMeshVertexCount(self) -> int:
        return self._vertex_end - self._vertex_begin

    def lineMeshElementCount(self) -> int:
        return self._index_end - self._index_begin

    @property
    def extruder(self):
        return self._extruder

    @property
    def types(self):
        return self._types

    @property
    def lineLengths(self):
        data_array = numpy.array(self._data)
        return numpy.linalg.norm(data_array[1:] - data_array[:-1], axis=1)

    @property
    def data(self):
        return self._data

    @property
    def elementCount(self):
        return (self._index_end - self._index_begin) * 2  # The range of vertices multiplied by 2 since each vertex is used twice

    @property
    def lineWidths(self):
        return self._line_widths

    @property
    def lineThicknesses(self):
        return self._line_thicknesses

    @property
    def lineFeedrates(self):
        return self._line_feedrates

    @property
    def jumpMask(self):
        return self._jump_mask

    @property
    def meshLineCount(self):
        return self._mesh_line_count

    @property
    def jumpCount(self):
        return self._jump_count

    def getNormals(self) -> numpy.ndarray:
        """Calculate normals for the entire polygon using numpy.

        :return: normals for the entire polygon
        """

        normals = numpy.copy(self._data)
        normals[:, 1] = 0.0  # We are only interested in 2D normals

        # Calculate the edges between points.
        # The call to numpy.roll shifts the entire array by one
        # so that we end up subtracting each next point from the current, wrapping around.
        # This gives us the edges from the next point to the current point.
        normals = numpy.diff(normals, 1, 0)

        # Calculate the length of each edge using standard Pythagoras
        lengths = numpy.sqrt(normals[:, 0] ** 2 + normals[:, 2] ** 2)
        # The normal of a 2D vector is equal to its x and y coordinates swapped
        # and then x inverted. This code does that.
        normals[:, [0, 2]] = normals[:, [2, 0]]
        normals[:, 0] *= -1

        # Normalize the normals.
        normals[:, 0] /= lengths
        normals[:, 2] /= lengths

        return normals

    __color_map = None  # type: numpy.ndarray

    @classmethod
    def getColorMap(cls) -> List[List[Tuple[float, float, float, float]]]:
        """Gets the instance of the VersionUpgradeManager, or creates one."""

        if cls.__color_map is None:
            theme = cast(Theme, QtApplication.getInstance().getTheme())
            cls.__color_map = [
                [theme.getColor("layerview_none").getRgbF()],  # NoneType
                [theme.getColor("layerview_inset_0").getRgbF(),  # Inset0Type
                 theme.getColor("layerview_inset_0_overhang").getRgbF(), # Inset0Type + overhang attribute
                 theme.getColor("layerview_inset_0_bridge").getRgbF()], # Inset0Type + bridge attribute
                [theme.getColor("layerview_inset_x").getRgbF(),  # InsetXType
                 theme.getColor("layerview_inset_x_overhang").getRgbF(),  # InsetXType + overhang attribute
                 theme.getColor("layerview_inset_x_bridge").getRgbF()],  # InsetXType + bridge attribute
                [theme.getColor("layerview_skin").getRgbF(),  # SkinType
                 theme.getColor("layerview_skin_bridge").getRgbF()],  # SkinType + bridge attribute
                [theme.getColor("layerview_support").getRgbF()],  # SupportType
                [theme.getColor("layerview_skirt").getRgbF()],  # SkirtType
                [theme.getColor("layerview_infill").getRgbF()],  # InfillType
                [theme.getColor("layerview_support_infill").getRgbF()],  # SupportInfillType
                [theme.getColor("layerview_move_combing").getRgbF()],  # MoveUnretractedType
                [theme.getColor("layerview_move_retraction").getRgbF()],  # MoveRetractedType
                [theme.getColor("layerview_support_interface").getRgbF()],   # SupportInterfaceType
                [theme.getColor("layerview_prime_tower").getRgbF()],   # PrimeTowerType
                [theme.getColor("layerview_move_while_retracting").getRgbF()],  # MoveWhileRetracting
                [theme.getColor("layerview_move_while_unretracting").getRgbF()],  # MoveWhileUnretracting
                [theme.getColor("layerview_move_retraction").getRgbF()],  # StationaryRetractUnretract
            ]

        return cls.__color_map

    NumberOfColorVariants = 3  # Maximum number of color variants per line type, see getColorMap()

    @classmethod
    def getColorPalette(cls, brightness: float = 1.0) -> List[List[float]]:
        """Gets the colors of all the line types, flattened as a list of [r, g, b, a], to be given to the layer view
        shader. The color of a line type and color variant is at index `line_type * NumberOfColorVariants + variant`.

        The color variant is selected by the shader, out of the line type and the print attributes of the segment:
        * Inset0Type and InsetXType: 1 if overhanging, 2 if bridging (bridging takes precedence)
        * SkinType: 1 if bridging
        * Others: 0
        Line types that have fewer variants than NumberOfColorVariants use their default color (variant 0) for the
        missing ones.

        :param brightness: Factor applied to the red, green and blue components (used by the compatibility mode)
        """

        palette = []
        for variants in cls.getColorMap():
            for variant in range(cls.NumberOfColorVariants):
                red, green, blue, alpha = variants[variant] if variant < len(variants) else variants[0]
                palette.append([red * brightness, green * brightness, blue * brightness, alpha])
        return palette
