[shaders]
vertex41core =
    #version 410
    #include "common.glsl"
    #include "layers3d_common.glsl"

    // The joint on the outer side of a turn between two segments of a path: both segments are tubes that have their exact width, they
    // just cross each other on the inner side of the turn. On the outer side there is a gap, that is filled by 4 triangles that go
    // to an extremity placed like it would be with a spherical joint, and that have the colors of both segments.
    // The 4 triangles are drawn as a fan of 6 vertices around the extremity.
    uniform usamplerBuffer u_joints;  // R32UI: the entry of the first segment of each joint, the second segment is the next one
    uniform float u_straight_dot;  // The turns that are smaller than this (dot product of the normals) do not have a gap to fill

    // The vertices of the fan, with the ids: 0 top, 1 bottom, 2 outer corner of the first tube, 3 outer corner of the second tube, 4 extremity
    const int JOINT[6] = int[6](4, 0, 2, 1, 3, 0);

    void main()
    {
        int entry = int(texelFetch(u_joints, gl_InstanceID + u_instance_offset).x);
        if (entry < u_first_entry || entry >= u_last_entry || !segmentVisible(entry) || isTravelMove(int(entryMeta(entry).x)) || !connected(entry, true))
        {
            discardVertex();
            return;
        }

        vec3 start, end, normal;
        float size_x, size_y;
        segmentGeometry(entry, start, end, size_x, size_y, normal);

        vec3 start2, end2, normal2;
        float size_x2, size_y2;
        segmentGeometry(entry + 1, start2, end2, size_x2, size_y2, normal2);

        if (dot(normal, normal2) > u_straight_dot)
        {
            discardVertex();
            return;
        }

        float side = (dot(vec3(-normal2.z, 0.0, normal2.x), normal) > 0.0) ? -1.0 : 1.0;  // The outer side is the one the path turns away from
        vec3 up_sum = segmentUp(start, end, normal) + segmentUp(start2, end2, normal2);
        vec3 up = length(up_sum) > 0.001 ? normalize(up_sum) : segmentUp(start, end, normal);
        vec3 bisector = side * (normal + normal2);
        vec3 outer = length(bisector) > 0.001 ? normalize(bisector) : normalize(end - start);  // For a complete U-turn, the front
        vec3 corner1 = end + side * normal * size_x;  // The ring corners of the two tubes, at their exact position
        vec3 corner2 = end + side * normal2 * size_x2;
        vec3 extremity = end + outer * 0.5 * (size_x + size_x2);  // Where the extremity of a spherical joint would be
        float size_y_joint = 0.5 * (size_y + size_y2);
        vec3 top = end + up * size_y_joint;
        vec3 bottom = end - up * size_y_joint;
        bool flip = dot(cross(corner1 - top, extremity - top), outer + up) < 0.0;  // Keep the triangles facing outwards
        int id = JOINT[gl_VertexID];

        if (flip && (id == 2 || id == 3))
        {
            id = 5 - id;  // Reverses the winding of the triangles
        }

        vec3 position;
        vec3 vertex_normal;
        vec4 color;

        if (id == 0) { position = top; vertex_normal = up; }
        else if (id == 1) { position = bottom; vertex_normal = -up; }
        else if (id == 2) { position = corner1; vertex_normal = side * normal; }
        else if (id == 3) { position = corner2; vertex_normal = side * normal2; }
        else { position = extremity; vertex_normal = outer; }

        if (id == 2) { color = segmentColor(entry); }
        else if (id == 3) { color = segmentColor(entry + 1); }
        else { color = mix(segmentColor(entry), segmentColor(entry + 1), 0.5); }  // The colors are interpolated on the joint

        gl_Position = u_projectionMatrix * u_viewMatrix * vec4(position, 1.0);
        f_color = color;
        f_vertex = end;
        f_normal = vertex_normal;
    }

fragment41core =
    #version 410
    #include "layers3d_fragment.glsl"

[defaults]
u_positions = 0
u_dimensions = 1
u_meta = 2
u_joints = 4

u_layer_view_type = 1
u_shadow_last_entry = -1
u_extruder_opacity = [[1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0]]

u_minimumAlbedo = [0.1, 0.1, 0.1, 1.0]

u_show_travel_moves = 0
u_show_helpers = 1
u_show_skin = 1
u_show_infill = 1

u_min_feedrate = 0
u_max_feedrate = 1
u_min_thickness = 0
u_max_thickness = 1
u_min_line_width = 0
u_max_line_width = 1
u_min_flow_rate = 0
u_max_flow_rate = 1

u_instance_offset = 0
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
