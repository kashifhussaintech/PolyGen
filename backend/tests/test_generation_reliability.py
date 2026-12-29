import sqlite3
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app.providers import huggingface_space as hf
from app.services import jobs, orchestrator


@pytest.mark.parametrize('kind', ['text', 'image'])
def test_retry_reconnects_after_capacity_failure(kind, tmp_path, monkeypatch):
    provider = hf.HuggingFaceSpaceProvider()
    source = tmp_path / 'input.png'
    source.write_bytes(b'image')
    result = tmp_path / 'model.glb'
    result.touch()
    first, second = Mock(), Mock()
    first.predict.side_effect = RuntimeError('Capacity unavailable')
    second.predict.return_value = str(result)
    monkeypatch.setattr(provider, '_create_client', Mock(side_effect=[first, second]))
    monkeypatch.setattr(hf.time, 'sleep', lambda _: None)
    if kind == 'text':
        output = provider.generate('retry test')
    else:
        output = provider.generate_from_image(str(source))
    assert output == str(result)
    assert first.predict.call_count == second.predict.call_count == 1
    assert first.predict.call_args == second.predict.call_args


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / 'jobs.db'
    monkeypatch.setattr(jobs, 'DATABASE_PATH', path)
    return path


@pytest.mark.parametrize('status,lookup', [('queued', 'detail'), ('running', 'detail'), ('running', 'list')])
def test_interrupted_jobs_expire_without_reviving(database, status, lookup):
    stale = jobs.create_job('stale', 'huggingface_space')['id']
    active = jobs.create_job('active', 'huggingface_space')['id']
    jobs.update_job(active, status='running')
    old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    with sqlite3.connect(database) as con:
        con.execute('UPDATE jobs SET created_at=?', (old,))
        con.execute('UPDATE jobs SET status=?, updated_at=? WHERE id=?', (status, old, stale))
    row = jobs.get_job(stale) if lookup == 'detail' else next(j for j in jobs.list_jobs() if j['id'] == stale)
    assert row['status'] == 'failed'
    assert jobs.get_job(active)['status'] == 'running'
    assert jobs.update_job(stale, status='succeeded')['status'] == 'failed'
    assert jobs.update_job(stale, status='running')['status'] == 'failed'


def test_text_failure_safe_in_storage_and_logs(database, monkeypatch, capsys):
    provider = Mock()
    provider.generate.side_effect = RuntimeError('private diagnostic')
    monkeypatch.setattr(orchestrator, 'HuggingFaceSpaceProvider', lambda: provider)
    monkeypatch.setattr(orchestrator, 'GENERATION_PROVIDER', 'huggingface_space')
    job = jobs.create_job('sphere', 'huggingface_space')
    orchestrator.run_generation(job['id'], 'sphere')
    assert 'private diagnostic' not in capsys.readouterr().err
    with sqlite3.connect(database) as con:
        assert con.execute('SELECT status, error FROM jobs').fetchone() == ('failed', 'generation_failed')


def test_historical_errors_hidden_from_job_endpoints(database):
    from app.api import routes

    user = {'id': 'owner'}
    job = jobs.create_job('sphere', 'huggingface_space', user_id=user['id'])
    jobs.update_job(job['id'], status='failed', message='private diagnostic', error='ValueError: private diagnostic')
    for row in (routes.get_jobs(user)['items'][0], routes.get_job_status(job['id'], user)):
        assert 'private diagnostic' not in str(row)
        assert row['status'] == 'failed'
        assert row['message']


@pytest.mark.parametrize('kind', ['text', 'image'])
def test_offline_pipeline_stores_valid_glb(kind, database, tmp_path, monkeypatch):
    import trimesh
    from PIL import Image
    from app.services import assets, storage

    monkeypatch.setattr(assets, 'DATABASE_PATH', database)
    monkeypatch.setattr(storage, 'STORAGE_DIR', tmp_path)
    monkeypatch.setattr(storage, 'R2_ENDPOINT', '')
    monkeypatch.setattr(orchestrator, 'GENERATION_PROVIDER', 'huggingface_space')
    model = tmp_path / 'generated.glb'
    trimesh.creation.box().export(model)
    client = Mock()
    client.predict.return_value = str(model)
    monkeypatch.setattr(hf.HuggingFaceSpaceProvider, '_create_client', lambda self: client)
    job = jobs.create_job('test box', 'huggingface_space', input_type=kind, user_id='owner')
    if kind == 'text':
        orchestrator.run_generation(job['id'], 'test box', 'owner')
        assert client.predict.call_args.kwargs['api_name'] == hf.HF_API_NAME
    else:
        source = tmp_path / 'box.png'
        Image.new('RGB', (128, 128)).save(source)
        orchestrator.run_image_generation(job['id'], str(source), source.name, 'owner')
        assert not source.exists()
        assert client.predict.call_args.kwargs['api_name'] == hf.HF_IMAGE_API_NAME
    result = jobs.get_job(job['id'], 'owner')
    assert result['status'] == 'succeeded'
    with sqlite3.connect(database) as con:
        assert con.execute('SELECT id FROM assets WHERE user_id=?', ('owner',)).fetchone() == (result['asset_id'],)
