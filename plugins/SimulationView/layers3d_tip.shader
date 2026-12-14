[shaders]
vertex41core =
    #version 410
    #include "common.glsl"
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
        vec3 up = segmentUp(start, end, normal);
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

#include "layers3d_common_uniforms.glsl"

[defaults]
u_tips = 3

u_instance_offset = 0
u_static_tips = 0
