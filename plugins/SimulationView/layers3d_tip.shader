[shaders]
vertex41core =
    #version 410
    #include "layers3d_common.glsl"

    // The tip of a segment that has a free end: the end of a path, a neighbour segment that is hidden or of another kind, or the end of
    // the displayed range: a pyramid of 4 triangles, that goes beyond the end of the segment by its half width.
    uniform usamplerBuffer u_tips;  // R32UI: the entry of the segment * 2, + 1 for the tip at its end, + 0 for the tip at its start
    uniform int u_static_tips;  // The number of elements of the list that are drawn. There are 2 more instances, for the 2 ends of the displayed range.

    // The triangles, with the ids: 0 left, 1 top, 2 right, 3 bottom, 4 tip
    const int TIP_START[12] = int[12](0, 1, 4, 4, 1, 2, 2, 3, 4, 4, 3, 0);
    const int TIP_END[12] = int[12](2, 1, 4, 4, 1, 0, 0, 3, 4, 4, 3, 2);

    void main()
    {
        int entry;
        bool at_end;
        if (gl_InstanceID < u_static_tips)
        {
            uint value = texelFetch(u_tips, gl_InstanceID + u_instance_offset).x;
            entry = int(value >> 1);
            at_end = (value & 1u) != 0u;
        }
        else if (gl_InstanceID == u_static_tips)
        {
            entry = u_first_entry;  // The displayed range can start in the middle of a path
            at_end = false;
        }
        else
        {
            entry = u_last_entry;  // And end in the middle of a path
            at_end = true;
        }
        if (entry < u_first_entry || entry > u_last_entry || !segmentVisible(entry) || isTravelMove(int(entryMeta(entry).x)) || connected(entry, at_end))
        {
            discardVertex();
            return;
        }
        int id = at_end ? TIP_END[gl_VertexID] : TIP_START[gl_VertexID];
        vec3 start, end, normal;
        float size_x, size_y;
        segmentGeometry(entry, start, end, size_x, size_y, normal);
        vec3 center = at_end ? end : start;
        vec3 head = normalize(end - start);
        vec3 up = vec3(0.0, 1.0, 0.0);
        vec3 position;
        vec3 vertex_normal;
        if (id == 0) { position = center - normal * size_x; vertex_normal = -normal; }
        else if (id == 1) { position = center + up * size_y; vertex_normal = up; }
        else if (id == 2) { position = center + normal * size_x; vertex_normal = normal; }
        else if (id == 3) { position = center - up * size_y; vertex_normal = -up; }
        else { position = at_end ? center + head * size_x : center - head * size_x; vertex_normal = at_end ? head : -head; }
        gl_Position = u_projectionMatrix * u_viewMatrix * vec4(position, 1.0);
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
