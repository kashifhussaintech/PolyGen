from pathlib import Path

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

    try:
        scene = trimesh.load(str(path), force="scene", process=False)
    except Exception as exc:
        raise ValueError(
            f"Could not parse generated 3D asset: {type(exc).__name__}"
        ) from exc

    if not isinstance(scene, trimesh.Scene):
        raise ValueError("Generated asset did not contain a valid 3D scene")

    meshes = [
        geometry
        for geometry in scene.geometry.values()
        if isinstance(geometry, trimesh.Trimesh)
    ]

    if not meshes:
        raise ValueError("Generated asset contains no triangle meshes")

    total_vertices = 0
    total_faces = 0
    all_watertight = True
    all_bounds = []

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

    return {
        "valid": True,
        "mesh_count": len(meshes),
        "vertex_count": total_vertices,
        "face_count": total_faces,
        "is_watertight": all_watertight,
        "bounds": combined_bounds.tolist(),
    }, meshes
