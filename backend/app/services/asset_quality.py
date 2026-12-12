"""Lightweight, deterministic geometry quality analysis for generated assets.

This is a geometry heuristic, not an AI evaluation and not a guarantee of
manufacturing/game-engine suitability. It does not mutate the source asset.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

MAX_ANALYSIS_BYTES = 100 * 1024 * 1024
SUPPORTED_FORMATS = {".glb", ".gltf", ".ply", ".obj"}


def _round(value: float, digits: int = 4) -> float:
    value = float(value)
    if not np.isfinite(value):
        return 0.0
    return round(value, digits)


def _load_meshes(path: Path) -> list[trimesh.Trimesh]:
    loaded = trimesh.load(path, force="scene", process=False)
    if isinstance(loaded, trimesh.Trimesh):
        meshes = [loaded]
    elif isinstance(loaded, trimesh.Scene):
        meshes = [
            geometry for geometry in loaded.geometry.values()
            if isinstance(geometry, trimesh.Trimesh) and not geometry.is_empty
        ]
    else:
        meshes = []

    if not meshes:
        raise ValueError("No triangle mesh geometry was found in the asset")
    return meshes


def count_components(mesh: trimesh.Trimesh) -> int:
    """Count face groups without copying every component into a new mesh."""
    n = len(mesh.faces)
    pairs = mesh.face_adjacency
    if not len(pairs):
        return n
    graph = csr_matrix((np.ones(len(pairs), dtype=np.uint8), (pairs[:, 0], pairs[:, 1])),
                       shape=(n, n))
    return int(connected_components(graph, directed=False, return_labels=False))


def analyze_asset_quality(file_path: str | Path, *, meshes: list[trimesh.Trimesh] | None = None) -> dict[str, Any]:
    """Return transparent geometry metrics and conservative recommendations."""
    path = Path(file_path)

    if path.suffix.lower() not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported 3D format for quality analysis: {path.suffix}")
    if not path.is_file():
        raise ValueError("Asset file does not exist")
    size_bytes = path.stat().st_size
    if size_bytes <= 0:
        raise ValueError("Asset file is empty")
    if size_bytes > MAX_ANALYSIS_BYTES:
        raise ValueError(
            f"Asset exceeds the {MAX_ANALYSIS_BYTES // (1024 * 1024)} MB analysis limit"
        )

    if meshes is None:
        meshes = _load_meshes(path)
    usable = []
    warnings: list[str] = []
    recommendations: list[str] = []

    for mesh in meshes:
        if len(mesh.vertices) and len(mesh.faces):
            usable.append(mesh)
    if not usable:
        raise ValueError("Asset contains no usable vertices and faces")

    vertex_count = sum(len(mesh.vertices) for mesh in usable)
    face_count = sum(len(mesh.faces) for mesh in usable)
    watertight_count = sum(bool(mesh.is_watertight) for mesh in usable)
    winding_count = sum(bool(mesh.is_winding_consistent) for mesh in usable)
    component_count = sum(count_components(mesh) for mesh in usable)

    combined_bounds = np.asarray([
        np.min([np.asarray(mesh.bounds)[0] for mesh in usable], axis=0),
        np.max([np.asarray(mesh.bounds)[1] for mesh in usable], axis=0),
    ], dtype=float)
    dimensions = combined_bounds[1] - combined_bounds[0]
    finite_dimensions = np.isfinite(dimensions).all()
    dimensions_safe = [max(0.0, _round(v, 5)) for v in dimensions]

    if watertight_count < len(usable):
        warnings.append("One or more mesh parts are not watertight.")
        recommendations.append(
            "Inspect open boundaries if the asset is intended for 3D printing or solid-volume workflows."
        )
    if winding_count < len(usable):
        warnings.append("One or more mesh parts have inconsistent face winding.")
        recommendations.append(
            "Review face normals and winding before downstream physics or fabrication use."
        )
    if component_count > 1:
        warnings.append(f"The asset contains {component_count} disconnected mesh components.")
        recommendations.append(
            "Check whether disconnected parts are intentional; combine or separate them in a 3D editor as needed."
        )
    if face_count > 500_000:
        warnings.append("High polygon count may affect browser preview performance.")
        recommendations.append(
            "Consider creating a separate decimated preview derivative; preserve the original export."
        )
    if size_bytes > 25 * 1024 * 1024:
        warnings.append("Large file size may increase loading and transfer time.")
        recommendations.append(
            "Consider texture and geometry optimization on a separate derivative."
        )
    if not finite_dimensions or np.any(dimensions <= 1e-9):
        warnings.append("The asset has invalid or near-zero bounds on at least one axis.")
        recommendations.append(
            "Inspect object scale and geometry before using the asset downstream."
        )
    if not warnings:
        recommendations.append(
            "No major geometry warnings were detected by this lightweight inspection."
        )

    # A simple explainable heuristic; it is not a learned quality metric.
    score = 100
    score -= 18 * (len(usable) - watertight_count)
    score -= 12 * (len(usable) - winding_count)
    score -= 8 if component_count > 1 else 0
    score -= 8 if face_count > 500_000 else 0
    score -= 8 if not finite_dimensions or np.any(dimensions <= 1e-9) else 0
    score = max(0, min(100, int(score)))

    if score >= 85:
        grade = "strong"
    elif score >= 65:
        grade = "review"
    else:
        grade = "attention"

    return {
        "schema_version": 1,
        "available": True,
        "analyzer": "polygen_geometry_heuristic_v1",
        "score": score,
        "grade": grade,
        "score_note": "Deterministic geometry heuristic; not an AI score or a guarantee of production readiness.",
        "mesh_count": len(usable),
        "vertex_count": int(vertex_count),
        "face_count": int(face_count),
        "watertight_mesh_count": int(watertight_count),
        "winding_consistent_mesh_count": int(winding_count),
        "connected_component_count": int(component_count),
        "dimensions": dimensions_safe,
        "bounds": combined_bounds.tolist(),
        "file_size_bytes": int(size_bytes),
        "warnings": warnings,
        "recommendations": recommendations,
    }
