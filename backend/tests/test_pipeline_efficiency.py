import trimesh
from app.services import storage, assets
from app.services.asset_quality import count_components


def test_one_load_and_preserved_original(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "STORAGE_DIR", tmp_path)
    monkeypatch.setattr(storage, "R2_ACCESS_KEY_ID", "")
    src = tmp_path / "mesh.glb"
    trimesh.creation.icosphere(subdivisions=2).export(src)
    calls = []
    load = trimesh.load
    def counted(*args, **kwargs):
        calls.append(args)
        return load(*args, **kwargs)
    monkeypatch.setattr(trimesh, "load", counted)
    result = storage.save_generated_file(str(src), "Demo")
    assert len(calls) == 1
    assert src.read_bytes() == (tmp_path / result["filename"]).read_bytes()
    assert result["mesh_validation"]["face_count"] == result["quality_report"]["face_count"]


def test_single_mesh_with_two_bodies_and_isolated_triangle():
    triangle = trimesh.Trimesh(vertices=[[10,0,0],[11,0,0],[10,1,0]],faces=[[0,1,2]])
    mesh = trimesh.util.concatenate([trimesh.creation.box(), trimesh.creation.box(), triangle])
    assert count_components(mesh) == 3
    assert count_components(triangle) == 1


def test_asset_lookup_beyond_first_page(tmp_path, monkeypatch):
    monkeypatch.setattr(assets,"DATABASE_PATH",tmp_path/"library.db")
    for i in range(102):
        assets.save_asset(dict(id=str(i), name="box", filename=f"{i}.glb", format="GLB", storage="local", size_bytes=1))
    assert assets.asset_location("0")["filename"] == "0.glb"
    assert assets.asset_location("missing") is None
