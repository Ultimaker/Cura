[shaders]
vertex41core =
    #version 410
    #include "common.glsl"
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
        vec3 up = segmentUp(start, end, normal);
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

#include "layers3d_common_uniforms.glsl"
