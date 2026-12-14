// Code shared by all the vertex shaders of the layer view, whatever their version of GLSL (the 3D shaders and the ones of the compatibility
// mode). It has to compile in every version that is used, so it only declares what is needed by all of them, and only uses float operations.

// The colors by line type and color variant, see LineTypes.getColorPalette() (NumberOfColorVariants is 3)
uniform highp vec4 u_line_type_colors[45];

// Selects the color of a segment out of its line type and its print attributes (flags of PrintSegmentAttributes: 1 is overhanging, 2 is bridging)
// This has to be consistent with LineTypes.getColorPalette()
vec4 lineTypeColor(float line_type, float print_attributes)
{
    float type_index = min(floor(line_type + 0.5), 14.0);
    bool overhanging = mod(print_attributes, 2.0) > 0.5;
    bool bridging = mod(floor(print_attributes * 0.5), 2.0) > 0.5;
    int variant = 0;
    if (type_index == 1.0 || type_index == 2.0)  // Inset0Type and InsetXType
    {
        variant = bridging ? 2 : (overhanging ? 1 : 0);
    }
    else if (type_index == 3.0 && bridging)  // SkinType
    {
        variant = 1;
    }
    return u_line_type_colors[int(type_index) * 3 + variant];
}
