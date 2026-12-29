from pathlib import Path

import struct
import numpy as np
import trimesh


SUPPORTED_FORMATS = {".glb", ".gltf", ".ply", ".obj"}


def validate_mesh_file(file_path: str | Path) -> dict:
    return load_validated_meshes(file_path)[0]


def load_validated_meshes(file_path: str | Path) -> tuple[dict, list[trimesh.Trimesh]]:
    """Validate generated 3D geometry and return measurable quality metadata."""
    path = Path(file_path)

    if path.suffix.lower() not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported 3D format: {path.suffix}")

    if not path.is_file():
        raise ValueError("Generated 3D asset file does not exist")

    if path.stat().st_size == 0:
        raise ValueError("Generated 3D asset file is empty")

    size = path.stat().st_size
    if size > 100 * 1024 * 1024:
        raise ValueError("Asset exceeds the 100 MB validation limit")
    if path.suffix.lower() == ".glb":
        with path.open("rb") as stream:
            if size < 20 or stream.read(12) != struct.pack("<4sII", b"glTF", 2, size):
                raise ValueError("Could not parse GLB header or length")
            while stream.tell() < size:
                header = stream.read(8)
                if len(header) != 8:
                    raise ValueError("Could not parse GLB chunk")
                length, kind = struct.unpack("<I4s", header)
                if (stream.tell() == 20 and kind != b"JSON") or length % 4 or stream.tell() + length > size:
                    raise ValueError("Could not parse GLB chunk length or type")
                stream.seek(length, 1)

    try:
        scene = trimesh.load(str(path), force="scene", process=False)
    except Exception as exc:
        raise ValueError(
            f"Could not parse generated 3D asset: {type(exc).__name__}"
        ) from exc

    if not isinstance(scene, trimesh.Scene):
        raise ValueError("Generated asset did not contain a valid 3D scene")

    meshes = []
    budget = 0
    for node in scene.graph.nodes_geometry:
        matrix, key = scene.graph[node]
        geometry = scene.geometry[key]
        if not isinstance(geometry, trimesh.Trimesh):
            continue
        budget += len(geometry.faces)
        if budget > 2_000_000 or len(meshes) >= 2048:
            raise ValueError("Scene exceeds the triangle or instance limit")
        if not np.isfinite(matrix).all() or not np.isfinite(geometry.vertices).all():
            raise ValueError("Invalid vertex or node transform")
        meshes.append(geometry.copy().apply_transform(matrix))

    if not meshes:
        raise ValueError("Generated asset contains no triangle meshes")

    total_vertices = 0
    total_faces = 0
    all_watertight = True
    all_bounds = []
    warnings = []
    duplicate = degenerate = non_manifold = textured = 0
    winding = True

    for index, mesh in enumerate(meshes):
        vertices = np.asarray(mesh.vertices)
        faces = np.asarray(mesh.faces)

        if mesh.is_empty or len(vertices) == 0 or len(faces) == 0:
            raise ValueError(f"Mesh {index} is empty")

        if vertices.ndim != 2 or vertices.shape[1] != 3:
            raise ValueError(f"Mesh {index} has invalid vertex dimensions")

        if not np.isfinite(vertices).all():
            raise ValueError(f"Mesh {index} contains non-finite vertex coordinates")

        if faces.ndim != 2 or faces.shape[1] != 3:
            raise ValueError(f"Mesh {index} contains invalid triangle faces")

        if faces.min() < 0 or faces.max() >= len(vertices):
            raise ValueError(f"Mesh {index} contains invalid face indices")

        areas = mesh.area_faces
        if not np.isfinite(areas).all() or not np.any(areas > 0):
            raise ValueError(f"Mesh {index} contains only degenerate triangles or invalid areas")
        degenerate += int(np.count_nonzero(areas == 0))
        duplicate += int(len(faces) - len(np.unique(np.sort(faces, axis=1), axis=0)))
        non_manifold += int(np.count_nonzero(np.bincount(mesh.edges_unique_inverse) > 2))
        winding = winding and bool(mesh.is_winding_consistent)
        if mesh.visual.kind == "texture":
            textured += 1
            uv = getattr(mesh.visual, "uv", None)
            if uv is None or len(uv) != len(vertices) or not np.isfinite(uv).all():
                warnings.append(f"Mesh {index}: missing or invalid texture coordinates")
            if getattr(mesh.visual, "material", None) is None:
                warnings.append(f"Mesh {index}: missing material")
        bounds = np.asarray(mesh.bounds, dtype=float)

        if bounds.shape != (2, 3) or not np.isfinite(bounds).all():
            raise ValueError(f"Mesh {index} has invalid bounding dimensions")

        if np.any((bounds[1] - bounds[0]) <= 0):
            raise ValueError(f"Mesh {index} has zero-size dimensions")

        total_vertices += len(vertices)
        total_faces += len(faces)
        all_watertight = all_watertight and bool(mesh.is_watertight)
        all_bounds.append(bounds)

    combined_bounds = np.array([
        np.min([bounds[0] for bounds in all_bounds], axis=0),
        np.max([bounds[1] for bounds in all_bounds], axis=0),
    ])

    for count, label in ((degenerate, "zero-area triangles"), (duplicate, "duplicate faces"),
                         (non_manifold, "non-manifold edges")):
        if count:
            warnings.append(f"{count} {label}")
    if not all_watertight:
        warnings.append("Open or non-manifold surface")
    if not winding:
        warnings.append("Inconsistent face winding")
    if total_faces > 500_000:
        warnings.append("High triangle count for mobile viewing")
    return {
        "valid": True,
        "warnings": warnings,
        "duplicate_faces": duplicate,
        "degenerate_faces": degenerate,
        "non_manifold_edges": non_manifold,
        "textured_meshes": textured,
        "winding_consistent": winding,
        "mesh_count": len(meshes),
        "vertex_count": total_vertices,
        "face_count": total_faces,
        "is_watertight": all_watertight,
        "bounds": combined_bounds.tolist(),
    }, meshes
