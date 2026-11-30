import pytest
import trimesh

from app.services.mesh_validation import validate_mesh_file


def test_valid_glb_returns_geometry_metrics(tmp_path):
    path = tmp_path / "valid.glb"
    trimesh.creation.box().export(path)

    result = validate_mesh_file(path)

    assert result["valid"] is True
    assert result["mesh_count"] >= 1
    assert result["vertex_count"] >= 8
    assert result["face_count"] >= 12
    assert result["is_watertight"] is True
    assert len(result["bounds"]) == 2


def test_empty_file_is_rejected(tmp_path):
    path = tmp_path / "empty.glb"
    path.write_bytes(b"")

    with pytest.raises(ValueError, match="empty"):
        validate_mesh_file(path)


def test_invalid_glb_is_rejected(tmp_path):
    path = tmp_path / "invalid.glb"
    path.write_bytes(b"not a valid 3D asset")

    with pytest.raises(ValueError, match="parse"):
        validate_mesh_file(path)


def test_unsupported_format_is_rejected(tmp_path):
    path = tmp_path / "asset.xyz"
    path.write_bytes(b"data")

    with pytest.raises(ValueError, match="Unsupported"):
        validate_mesh_file(path)


def test_missing_file_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="does not exist"):
        validate_mesh_file(tmp_path / "missing.glb")
