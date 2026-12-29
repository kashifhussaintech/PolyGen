import numpy as np
import pytest
import trimesh
from app.services.mesh_validation import validate_mesh_file


def test_zero_area_triangle(tmp_path):
    path = tmp_path / "line.glb"
    trimesh.Trimesh([[0,0,0],[1,1,1],[2,2,2]], [[0,1,2]], process=False).export(path)
    with pytest.raises(ValueError, match="degenerate"):
        validate_mesh_file(path)


def test_instance_world_bounds(tmp_path):
    scene = trimesh.Scene()
    scene.add_geometry(trimesh.creation.box(), geom_name="cube")
    scene.graph.update(frame_to="second", geometry="cube", matrix=trimesh.transformations.translation_matrix([4,2,1]))
    path = tmp_path / "instances.glb"
    scene.export(path)
    report = validate_mesh_file(path)
    np.testing.assert_allclose(report["bounds"], [[-.5,-.5,-.5],[4.5,2.5,1.5]])
    assert report["mesh_count"] == 2


def test_glb_length(tmp_path):
    path = tmp_path / "bad.glb"
    path.write_bytes(trimesh.creation.box().export(file_type="glb") + b"junk")
    with pytest.raises(ValueError, match="GLB"):
        validate_mesh_file(path)


def test_duplicate_quality_warning(tmp_path):
    cube = trimesh.creation.box()
    cube.faces = np.vstack([cube.faces, cube.faces[0]])
    path = tmp_path / "dup.glb"
    cube.export(path)
    report = validate_mesh_file(path)
    assert report["valid"] and report["warnings"]
    assert report["duplicate_faces"] == 1
    assert report["non_manifold_edges"] == 3


def test_inflight_requests_are_user_scoped(tmp_path, monkeypatch):
    from app.services import jobs
    monkeypatch.setattr(jobs, "DATABASE_PATH", tmp_path / "jobs.db")
    def submit(user):
        return jobs.create_job("red sphere", "space", user_id=user, request_digest="same")
    first = submit("a")
    assert submit("a")["id"] == first["id"]
    assert submit("b")["id"] != first["id"]
    jobs.update_job(first["id"], status="failed")
    assert submit("a")["id"] != first["id"]
