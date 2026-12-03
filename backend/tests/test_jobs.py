import sqlite3

import app.services.jobs as jobs


def test_legacy_jobs_table_migrates_without_data_loss(tmp_path, monkeypatch):
    database_path = tmp_path / "legacy.db"
    with sqlite3.connect(database_path) as con:
        con.execute(
            """
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY,
                prompt TEXT NOT NULL,
                status TEXT NOT NULL,
                provider TEXT NOT NULL,
                created_at TEXT NOT NULL,
                message TEXT
            )
            """
        )
        con.execute(
            "INSERT INTO jobs (id, prompt, status, provider, created_at, message) VALUES (?, ?, ?, ?, ?, ?)",
            ("legacy-job", "An older text prompt", "succeeded", "huggingface_space", "2026-01-01T00:00:00+00:00", "done"),
        )

    monkeypatch.setattr(jobs, "DATABASE_PATH", database_path)

    legacy = jobs.get_job("legacy-job")
    assert legacy["prompt"] == "An older text prompt"
    assert legacy["input_type"] == "text"
    assert legacy["image_filename"] is None
    assert legacy["image_content_type"] is None
    assert legacy["image_size_bytes"] is None

    created = jobs.create_job(
        "Image: reference.png",
        "huggingface_space",
        input_type="image",
        image_filename="reference.png",
        image_content_type="image/png",
        image_size_bytes=1024,
    )

    assert created["input_type"] == "image"
    assert jobs.get_job(created["id"])["image_filename"] == "reference.png"
