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
