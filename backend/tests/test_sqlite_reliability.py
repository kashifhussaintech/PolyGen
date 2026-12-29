from concurrent.futures import ThreadPoolExecutor

from app.core.sqlite import DEFAULT_BUSY_TIMEOUT_MS, connect_database


def test_connection_enables_wal_and_busy_timeout(tmp_path):
    database = tmp_path / "reliability.db"
    with connect_database(database) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == DEFAULT_BUSY_TIMEOUT_MS
        assert connection.execute("PRAGMA synchronous").fetchone()[0] == 1  # NORMAL


def test_concurrent_connections_do_not_drop_writes(tmp_path):
    database = tmp_path / "concurrent.db"
    with connect_database(database) as connection:
        connection.execute("CREATE TABLE writes (worker INTEGER, sequence INTEGER, PRIMARY KEY(worker, sequence))")

    def write_batch(worker_id):
        with connect_database(database) as connection:
            connection.executemany(
                "INSERT INTO writes(worker, sequence) VALUES (?, ?)",
                [(worker_id, sequence) for sequence in range(30)],
            )

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(write_batch, range(8)))

    with connect_database(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM writes").fetchone()[0] == 240
        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


def test_connection_creates_parent_directory(tmp_path):
    database = tmp_path / "nested" / "data" / "polygen.db"
    with connect_database(database) as connection:
        connection.execute("CREATE TABLE healthcheck (id INTEGER PRIMARY KEY)")
    assert database.is_file()


def test_concurrent_legacy_schema_upgrade_preserves_existing_data(tmp_path):
    from contextlib import closing

    from app.core.sqlite import ensure_columns

    database = tmp_path / "legacy.db"
    with closing(connect_database(database)) as connection, connection:
        connection.execute("CREATE TABLE records (id INTEGER PRIMARY KEY, name TEXT)")
        connection.execute("INSERT INTO records VALUES (1, 'existing')")

    def upgrade(_):
        with closing(connect_database(database, isolation_level=None)) as connection:
            ensure_columns(connection, "records", {"metadata": "TEXT", "attempt": "INTEGER DEFAULT 0"})

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(upgrade, range(16)))

    with closing(connect_database(database)) as connection:
        assert tuple(connection.execute("SELECT name, metadata, attempt FROM records").fetchone()) == (
            "existing", None, 0,
        )


def test_concurrent_jobs_legacy_upgrade_adds_request_digest_once(tmp_path, monkeypatch):
    """Parallel first requests on a pre-digest DB must not 500 on ALTER TABLE."""
    from contextlib import closing

    from app.services import jobs

    database = tmp_path / "legacy-jobs.db"
    with closing(connect_database(database)) as connection, connection:
        connection.execute(
            "CREATE TABLE jobs (id TEXT PRIMARY KEY, prompt TEXT NOT NULL,"
            " status TEXT NOT NULL, provider TEXT NOT NULL, created_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO jobs VALUES ('job-1', 'a mug', 'succeeded', 'demo', '2026-01-01T00:00:00+00:00')"
        )
    monkeypatch.setattr(jobs, "DATABASE_PATH", database)

    def connect_and_close(_):
        with closing(jobs._connect()):
            pass

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(connect_and_close, range(32)))

    with closing(connect_database(database)) as connection:
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(jobs)")}
        assert "request_digest" in columns
        assert connection.execute("SELECT prompt FROM jobs WHERE id='job-1'").fetchone()[0] == "a mug"
