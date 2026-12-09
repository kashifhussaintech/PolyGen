# Day 05 — SQLite Reliability

## Scope

This change standardizes SQLite connection behavior for the generation-job and
asset metadata stores. It does not change table schemas, data formats, API
responses, or generation/Foundry workflows.

## Connection policy

`app.core.sqlite.connect_database`:

- creates the database parent directory when needed;
- enables WAL mode for databases that are not already in WAL mode;
- sets a 30-second SQLite busy timeout on every connection;
- uses `synchronous=NORMAL` while WAL is enabled;
- returns row objects compatible with existing service code.

The Foundry project, dataset, and experiment-run services already enable WAL
and use a 30-second connection timeout. This phase centralizes the connection
policy for the generation-job and asset stores, including an explicit busy
timeout and WAL-compatible synchronous setting.

## Validation

`backend/tests/test_sqlite_reliability.py` verifies WAL mode, the busy
timeout, parent-directory creation, and concurrent writes from eight independent
connections. The concurrency test asserts that all 240 committed rows are
present; it does not claim unlimited write parallelism.

## Operational boundary

SQLite serializes writers even in WAL mode. This is a local/small-deployment
hardening step, not a substitute for load testing or PostgreSQL when concurrent
write volume grows. Back up the database using SQLite's backup API or a
consistent snapshot procedure; do not copy only the main `.db` file while WAL
transactions may still be active.