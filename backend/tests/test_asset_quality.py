import trimesh
import pytest

from app.services.asset_quality import analyze_asset_quality


def test_valid_glb_returns_quality_report(tmp_path):
    path = tmp_path / "valid.glb"
    trimesh.creation.box().export(path)

    result = analyze_asset_quality(path)

    assert result["available"] is True
    assert result["score"] >= 85
    assert result["grade"] == "strong"
    assert result["mesh_count"] >= 1
    assert result["vertex_count"] >= 8
    assert result["face_count"] >= 12
    assert result["watertight_mesh_count"] >= 1
    assert result["connected_component_count"] >= 1
    assert isinstance(result["warnings"], list)
    assert isinstance(result["recommendations"], list)


def test_disconnected_components_are_reported(tmp_path):
    path = tmp_path / "disconnected.glb"

    scene = trimesh.Scene()
    first = trimesh.creation.box()
    second = trimesh.creation.box()
    second.apply_translation([3, 0, 0])

    scene.add_geometry(first, geom_name="box_one", node_name="box_one")
    scene.add_geometry(second, geom_name="box_two", node_name="box_two")
    scene.export(path)

    result = analyze_asset_quality(path)

    assert result["connected_component_count"] == 2
    assert any(
        "disconnected" in warning.lower()
        for warning in result["warnings"]
    )

def test_empty_asset_is_rejected(tmp_path):
    path = tmp_path / "empty.glb"
    path.write_bytes(b"")

    with pytest.raises(ValueError, match="empty"):
        analyze_asset_quality(path)


def test_unsupported_format_is_rejected(tmp_path):
    path = tmp_path / "asset.xyz"
    path.write_bytes(b"data")

    with pytest.raises(ValueError, match="Unsupported"):
        analyze_asset_quality(path)


def test_missing_asset_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="does not exist"):
        analyze_asset_quality(tmp_path / "missing.glb")
