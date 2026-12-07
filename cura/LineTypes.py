# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from typing import cast

from UM.Qt.Bindings.Theme import Theme
from UM.Qt.QtApplication import QtApplication


class LineTypes:
    """The types of the line segments of the layer view, as they are given by the engine, and their colors."""

    NoneType: int = 0
    Inset0Type: int = 1
    InsetXType: int = 2
    SkinType: int = 3
    SupportType: int = 4
    SkirtType: int = 5
    InfillType: int = 6
    SupportInfillType: int = 7
    MoveUnretractedType: int = 8
    MoveRetractedType: int = 9
    SupportInterfaceType: int = 10
    PrimeTowerType: int = 11
    MoveWhileRetractingType: int = 12
    MoveWhileUnretractingType: int = 13
    StationaryRetractUnretract: int = 14
    NumberOfTypes: int = 15

    TravelTypes: tuple[int, ...] = (MoveUnretractedType, MoveRetractedType, MoveWhileRetractingType, MoveWhileUnretractingType)
    """The types of the travel moves."""

    __color_map: list[list[tuple[float, float, float, float]]] | None = None

    @classmethod
    def getColorMap(cls) -> list[list[tuple[float, float, float, float]]]:
        """Gets the colors of each line type: a list with the possible colors of each type. The first one is the default
        color of the type, the others are used for the segments that have specific print attributes."""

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

    NumberOfColorVariants: int = 3  # Maximum number of color variants per line type, see getColorMap()

    @classmethod
    def getColorPalette(cls, brightness: float = 1.0) -> list[list[float]]:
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
