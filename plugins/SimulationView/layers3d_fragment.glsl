in lowp vec4 f_color;
in lowp vec3 f_normal;
in lowp vec3 f_vertex;

out vec4 frag_color;

uniform mediump vec4 u_ambientColor;
uniform mediump vec4 u_minimumAlbedo;
uniform highp vec3 u_lightPosition;

void main()
{
    mediump vec4 finalColor = vec4(0.0);
    float alpha = f_color.a;

    finalColor.rgb += f_color.rgb * 0.2 + u_minimumAlbedo.rgb;

    highp vec3 normal = normalize(f_normal);
    highp vec3 light_dir = normalize(u_lightPosition - f_vertex);

    // Diffuse Component
    highp float NdotL = clamp(dot(normal, light_dir), 0.0, 1.0);
    finalColor += (NdotL * f_color);
    finalColor.a = alpha;  // Do not change alpha in any way

    frag_color = finalColor;
}
