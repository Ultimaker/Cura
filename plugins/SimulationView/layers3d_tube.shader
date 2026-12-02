[shaders]
vertex41core =
    #version 410
    #include "layers3d_common.glsl"

    // The tube of a segment, as a triangle strip of 14 vertices: the 4 vertices of the ring at the start of the segment and the
    // 4 of the ring at the end are the ids 0..7 (the bit 0 is 1 for the end, the other bits are the left, top, right and bottom of
    // the ring). The vertices at both ends of the strip are repeated to chain the strips of all the segments with degenerated triangles.
    const int TUBE[14] = int[14](0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 0, 1, 1, 1);

    void main()
    {
        int entry = gl_VertexID / 14;
        int ring_id = TUBE[gl_VertexID - entry * 14];
        if (entry < u_first_entry || entry > u_last_entry || !segmentVisible(entry))
        {
            discardVertex();
            return;
        }
        bool at_end = (ring_id & 1) == 1;
        int ring_vertex = ring_id >> 1;
        vec3 start, end, normal;
        float size_x, size_y;
        segmentGeometry(entry, start, end, size_x, size_y, normal);
        vec3 center = at_end ? end : start;
        vec3 up = vec3(0.0, 1.0, 0.0);
        vec3 offset;
        vec3 vertex_normal;
        if (ring_vertex == 0) { offset = -normal * size_x; vertex_normal = -normal; }
        else if (ring_vertex == 1) { offset = up * size_y; vertex_normal = up; }
        else if (ring_vertex == 2) { offset = normal * size_x; vertex_normal = normal; }
        else { offset = -up * size_y; vertex_normal = -up; }
        gl_Position = u_projectionMatrix * u_viewMatrix * vec4(center + offset, 1.0);
        f_color = segmentColor(entry);
        f_vertex = center;
        f_normal = vertex_normal;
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
