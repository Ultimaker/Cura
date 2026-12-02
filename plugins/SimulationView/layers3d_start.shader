[shaders]
vertex41core =
    #version 410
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

[defaults]
u_positions = 0
u_dimensions = 1
u_meta = 2
u_tips = 3
u_joints = 4
u_starts = 5

u_layer_view_type = 1
u_shadow_last_entry = -1
u_extruder_opacity = [[1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0]]

u_ambientColor = [0.3, 0.3, 0.3, 0.0]
u_minimumAlbedo = [0.1, 0.1, 0.1, 1.0]
u_starts_color = [1.0, 1.0, 1.0, 1.0]

u_show_travel_moves = 0
u_show_helpers = 1
u_show_skin = 1
u_show_infill = 1
u_show_starts = 1

u_min_feedrate = 0
u_max_feedrate = 1
u_min_thickness = 0
u_max_thickness = 1
u_min_line_width = 0
u_max_line_width = 1
u_min_flow_rate = 0
u_max_flow_rate = 1

u_instance_offset = 0
u_static_tips = 0
u_straight_dot = 0.999
u_first_entry = 0
u_last_entry = -1
u_partial_entry = -1
u_partial_ratio = 1.0

[bindings]
u_modelMatrix = model_matrix
u_viewMatrix = view_matrix
u_projectionMatrix = projection_matrix
u_lightPosition = light_0_position
