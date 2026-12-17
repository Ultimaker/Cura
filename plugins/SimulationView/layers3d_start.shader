[shaders]
vertex41core =
    #version 410
    #include "common.glsl"
    #include "layers3d_common.glsl"

    // The cubes that mark the starts of some paths (the outer walls and the supports), as triangle strips of 14 vertices
    uniform usamplerBuffer u_starts;  // R32UI: the entry of the segment that starts the path
    uniform int u_show_starts;
    uniform lowp vec4 u_starts_color;

    const vec3 CORNER[14] = vec3[14](vec3(1.0, 1.0, 1.0), vec3(-1.0, 1.0, 1.0), vec3(1.0, -1.0, 1.0), vec3(-1.0, -1.0, 1.0), vec3(-1.0, -1.0, -1.0),
                                      vec3(-1.0, 1.0, 1.0), vec3(-1.0, 1.0, -1.0), vec3(1.0, 1.0, 1.0), vec3(1.0, 1.0, -1.0), vec3(1.0, -1.0, 1.0),
                                      vec3(1.0, -1.0, -1.0), vec3(-1.0, -1.0, -1.0), vec3(1.0, 1.0, -1.0), vec3(-1.0, 1.0, -1.0));

    void main()
    {
        int entry = int(texelFetch(u_starts, gl_InstanceID + u_instance_offset).x);
        if (u_show_starts == 0 || entry <= u_shadow_last_entry || entry < u_first_entry || entry > u_last_entry || !segmentVisible(entry))
        {
            discardVertex();
            return;
        }

        vec3 start, end, normal;
        float size_x, size_y;
        segmentGeometry(entry, start, end, size_x, size_y, normal);

        float w = max(0.05, size_x);
        float h = max(0.05, size_y);
        vec3 corner = CORNER[gl_VertexID];
        vec3 position = start + corner * vec3(w, h, w);
        gl_Position = u_projectionMatrix * u_viewMatrix * vec4(position, 1.0);
        f_color = u_starts_color;
        f_vertex = position;
        f_normal = normalize(corner);
    }

fragment41core =
    #version 410
    #include "layers3d_fragment.glsl"

#include "layers3d_common_uniforms.glsl"

[defaults]
u_starts = 5

u_instance_offset = 0
u_show_starts = 1
u_starts_color = [1.0, 1.0, 1.0, 1.0]
