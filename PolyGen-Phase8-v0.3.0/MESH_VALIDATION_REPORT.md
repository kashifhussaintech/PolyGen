# Mesh validation report

## Evidence

Before repairs, all four new geometry tests failed. They demonstrated acceptance of an all-collinear triangle, incorrect transformed instance bounds, acceptance of a mismatched GLB length and missing duplicate diagnostics. All four passed after the fix. A fifth test verifies per-user in-flight job deduplication.

## Critical failures

Invalid GLB magic, version, declared size, first chunk type or chunk boundaries, invalid geometry indices, non-finite positions or transforms, empty meshes, zero-size dimensions and meshes without positive-area faces fail validation. Limits are 100 MiB, two million instanced triangles and 2,048 mesh instances. These are application limits. This is structural checking plus parsing, not a full Khronos conformance audit.

## Warnings

Mixed meshes with some zero-area faces remain usable with counts. Duplicate faces use sorted vertex indices. Edge incidence above two, open surfaces, inconsistent winding, missing UVs or materials for textured visuals and scenes over 500,000 triangles are flagged. Connected-component counts and quality recommendations appear in the existing heuristic report. Winding analysis does not prove outward-facing normals or texture fidelity.

## Real saved reference

The prior live red sphere GLB was validated without rewriting the source. It has 5,699,472 bytes, one mesh, 142,460 vertices and 284,912 faces. World dimensions are approximately 1.962 x 1.9785 x 1.98125 in model units. The surface was watertight with consistent winding, zero duplicates, zero degenerate faces and zero non-manifold edges. There were no texture meshes. The geometry heuristic scored 92/100 and warned of two disconnected components. Review these before fabrication. The rendered object was recognizably spherical and red. No inference quality comparison was possible under the current cloud quota.
