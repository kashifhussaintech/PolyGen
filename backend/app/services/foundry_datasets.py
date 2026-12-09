"""Dataset intake, inspection and persistence for PolyGen AI Model Foundry.

Uploads are stored under UUID-generated filenames. Client filenames are metadata
only and are never used to construct filesystem paths.
"""
import csv
import hashlib
import io
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import DATABASE_PATH, STORAGE_DIR
from app.services import foundry as foundry_service

MAX_DATASET_BYTES = 20 * 1024 * 1024
MAX_DATASET_ROWS = 100_000
MAX_DATASET_COLUMNS = 1_000
DEFAULT_PREVIEW_ROWS = 20
MAX_PREVIEW_ROWS = 100
SUPPORTED_FORMATS = {".csv", ".json", ".jsonl"}
DATASET_STORAGE_DIR = (STORAGE_DIR.parent / "datasets").resolve()


class DatasetTooLargeError(ValueError):
    """Raised when an upload exceeds the configured byte limit."""


def _now():
    return datetime.now(timezone.utc).isoformat()


def _connect():
    path = Path(DATABASE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS foundry_datasets (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            model_id TEXT,
            original_filename TEXT NOT NULL,
            storage_filename TEXT NOT NULL UNIQUE,
            format TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            row_count INTEGER NOT NULL,
            column_count INTEGER NOT NULL,
            sha256 TEXT,
            schema_json TEXT NOT NULL,
            validation_json TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_foundry_datasets_project
            ON foundry_datasets(project_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_foundry_datasets_model
            ON foundry_datasets(model_id, created_at);
        """
    )
    existing_columns = {row["name"] for row in con.execute("PRAGMA table_info(foundry_datasets)")}
    if "sha256" not in existing_columns:
        con.execute("ALTER TABLE foundry_datasets ADD COLUMN sha256 TEXT")
    return con


def _is_missing(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _value_type(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, str):
        candidate = value.strip()
        if not candidate:
            return "null"
        if candidate.lower() in {"true", "false"}:
            return "boolean"
        try:
            int(candidate)
            return "integer"
        except ValueError:
            try:
                float(candidate)
                return "number"
            except ValueError:
                return "string"
    return "string"


def _normalise_records(records):
    if not records:
        raise ValueError("Dataset contains no records")
    if len(records) > MAX_DATASET_ROWS:
        raise DatasetTooLargeError(f"Dataset exceeds the {MAX_DATASET_ROWS:,}-row limit")

    columns = []
    seen_columns = set()
    for record_number, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            raise ValueError(f"Record {record_number} must be a JSON object")
        for key in record:
            if not isinstance(key, str) or not key.strip():
                raise ValueError(f"Record {record_number} contains an empty column name")
            if key != key.strip():
                raise ValueError(f"Column names must not have leading or trailing spaces: {key!r}")
            if key not in seen_columns:
                seen_columns.add(key)
                columns.append(key)
                if len(columns) > MAX_DATASET_COLUMNS:
                    raise DatasetTooLargeError(f"Dataset exceeds the {MAX_DATASET_COLUMNS:,}-column limit")

    if not columns:
        raise ValueError("Dataset records do not contain any columns")

    missing_counts = {column: 0 for column in columns}
    observed_types = {column: set() for column in columns}
    duplicate_hashes = set()
    duplicate_rows = 0

    for record in records:
        canonical = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).digest()
        if digest in duplicate_hashes:
            duplicate_rows += 1
        else:
            duplicate_hashes.add(digest)
        for column in columns:
            value = record.get(column)
            if _is_missing(value):
                missing_counts[column] += 1
            else:
                observed_types[column].add(_value_type(value))

    schema_columns = []
    total_missing = 0
    for column in columns:
        missing = missing_counts[column]
        total_missing += missing
        kinds = observed_types[column]
        inferred_type = next(iter(kinds)) if len(kinds) == 1 else ("mixed" if kinds else "unknown")
        schema_columns.append({
            "name": column,
            "inferred_type": inferred_type,
            "missing_count": missing,
            "missing_percent": round((missing / len(records)) * 100, 2),
        })

    warnings = []
    if total_missing:
        warnings.append(f"{total_missing:,} missing values were found.")
    if duplicate_rows:
        warnings.append(f"{duplicate_rows:,} duplicate rows were found.")

    schema = {"columns": schema_columns, "column_count": len(columns), "row_count": len(records)}
    validation = {
        "is_valid": True,
        "checked_rows": len(records),
        "missing_value_count": total_missing,
        "duplicate_row_count": duplicate_rows,
        "warnings": warnings,
    }
    return schema, validation, "needs_review" if warnings else "ready"


def _parse_dataset(content, extension):
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Dataset must be encoded as UTF-8") from exc

    records = []
    if extension == ".csv":
        reader = csv.DictReader(io.StringIO(text, newline=""))
        if not reader.fieldnames:
            raise ValueError("CSV must contain a header row")
        headers = [header.strip() if header is not None else "" for header in reader.fieldnames]
        if any(not header for header in headers):
            raise ValueError("CSV contains an empty column name")
        if len(set(headers)) != len(headers):
            raise ValueError("CSV contains duplicate column names")
        for row_number, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f"CSV row {row_number} contains more values than the header")
            records.append({
                header: row.get(original)
                for header, original in zip(headers, reader.fieldnames)
            })
            if len(records) > MAX_DATASET_ROWS:
                raise DatasetTooLargeError(f"Dataset exceeds the {MAX_DATASET_ROWS:,}-row limit")
    elif extension == ".json":
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON at line {exc.lineno}, column {exc.colno}") from exc
        if not isinstance(parsed, list):
            raise ValueError("JSON dataset must be an array of objects")
        records = parsed
    elif extension == ".jsonl":
        for line_number, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL record on line {line_number}") from exc
            if not isinstance(record, dict):
                raise ValueError(f"JSONL record on line {line_number} must be an object")
            records.append(record)
            if len(records) > MAX_DATASET_ROWS:
                raise DatasetTooLargeError(f"Dataset exceeds the {MAX_DATASET_ROWS:,}-row limit")
    else:
        raise ValueError("Unsupported dataset format. Use CSV, JSON or JSONL")

    schema, validation, status = _normalise_records(records)
    return records, schema, validation, status


def _safe_original_filename(filename):
    supplied = (filename or "dataset").replace("\\", "/").split("/")[-1].strip()
    if not supplied or supplied in {".", ".."}:
        supplied = "dataset"
    if len(supplied) > 255:
        raise ValueError("Filename exceeds 255 characters")
    if any(ord(char) < 32 for char in supplied):
        raise ValueError("Filename contains unsupported control characters")
    return supplied


def _decode(row):
    if row is None:
        return None
    item = dict(row)
    item["schema"] = json.loads(item.pop("schema_json"))
    item["columns"] = item["schema"].get("columns", [])
    item["validation"] = json.loads(item.pop("validation_json"))
    item["sha256"] = item.get("sha256") or None
    item.pop("storage_filename", None)
    return item


def _ensure_dataset_sha256(dataset_id, storage_filename):
    storage_dir = Path(DATASET_STORAGE_DIR).resolve()
    path = (storage_dir / storage_filename).resolve()
    if path.parent != storage_dir or not path.is_file():
        raise FileNotFoundError("Stored dataset file is unavailable")
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    value = digest.hexdigest()
    with _connect() as con:
        con.execute(
            "UPDATE foundry_datasets SET sha256=? WHERE id=? AND (sha256 IS NULL OR sha256='')",
            (value, dataset_id),
        )
        row = con.execute("SELECT sha256 FROM foundry_datasets WHERE id=?", (dataset_id,)).fetchone()
    return row["sha256"] if row and row["sha256"] else value


def register_dataset(project_id, filename, content, model_id=None):
    if not isinstance(content, bytes):
        raise ValueError("Dataset content must be bytes")
    if not content:
        raise ValueError("Dataset file is empty")
    if len(content) > MAX_DATASET_BYTES:
        raise DatasetTooLargeError(f"Dataset exceeds the {MAX_DATASET_BYTES // (1024 * 1024)} MB upload limit")

    original_filename = _safe_original_filename(filename)
    extension = Path(original_filename).suffix.lower()
    if extension not in SUPPORTED_FORMATS:
        raise ValueError("Unsupported dataset format. Use .csv, .json or .jsonl")
    if not foundry_service.get_project(project_id):
        raise LookupError("Foundry project not found")
    if model_id:
        model = foundry_service.get_model(model_id)
        if not model:
            raise LookupError("Foundry model not found")
        if model.get("project_id") != project_id:
            raise ValueError("Selected model does not belong to the selected project")

    records, schema, validation, status = _parse_dataset(content, extension)
    dataset_id = str(uuid.uuid4())
    storage_filename = f"{dataset_id}{extension}"
    dataset_sha256 = hashlib.sha256(content).hexdigest()
    storage_dir = Path(DATASET_STORAGE_DIR).resolve()
    storage_dir.mkdir(parents=True, exist_ok=True)
    destination = (storage_dir / storage_filename).resolve()
    if destination.parent != storage_dir:
        raise ValueError("Invalid dataset storage path")

    destination.write_bytes(content)
    try:
        with _connect() as con:
            con.execute(
                """
                INSERT INTO foundry_datasets (
                    id, project_id, model_id, original_filename, storage_filename,
                    format, size_bytes, sha256, row_count, column_count, schema_json,
                    validation_json, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset_id, project_id, model_id, original_filename, storage_filename,
                    extension[1:], len(content), dataset_sha256, len(records), schema["column_count"],
                    json.dumps(schema, ensure_ascii=False, separators=(",", ":")),
                    json.dumps(validation, ensure_ascii=False, separators=(",", ":")),
                    status, _now(),
                ),
            )
    except Exception:
        destination.unlink(missing_ok=True)
        raise

    result = get_dataset(dataset_id)
    result["preview"] = records[:DEFAULT_PREVIEW_ROWS]
    return result


def list_datasets(project_id=None):
    with _connect() as con:
        if project_id:
            rows = con.execute(
                "SELECT * FROM foundry_datasets WHERE project_id=? ORDER BY created_at DESC LIMIT 500",
                (project_id,),
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT * FROM foundry_datasets ORDER BY created_at DESC LIMIT 500"
            ).fetchall()
    return [_decode(row) for row in rows]


def get_dataset(dataset_id):
    with _connect() as con:
        row = con.execute("SELECT * FROM foundry_datasets WHERE id=?", (dataset_id,)).fetchone()
    item = _decode(row)
    if item is not None and not item.get("sha256"):
        item["sha256"] = _ensure_dataset_sha256(dataset_id, row["storage_filename"])
    return item


def get_dataset_file(dataset_id):
    """Return a validated path and safe metadata for worker dataset transfer."""
    with _connect() as con:
        row = con.execute(
            "SELECT id, project_id, original_filename, storage_filename, format, size_bytes, sha256, row_count, status FROM foundry_datasets WHERE id=?",
            (dataset_id,),
        ).fetchone()
    if row is None:
        return None
    metadata = dict(row)
    storage_dir = Path(DATASET_STORAGE_DIR).resolve()
    path = (storage_dir / metadata["storage_filename"]).resolve()
    if path.parent != storage_dir or not path.is_file():
        raise FileNotFoundError("Stored dataset file is unavailable")
    if not metadata.get("sha256"):
        metadata["sha256"] = _ensure_dataset_sha256(dataset_id, metadata["storage_filename"])
    return path, metadata


def get_dataset_preview(dataset_id, limit=DEFAULT_PREVIEW_ROWS):
    if not 1 <= limit <= MAX_PREVIEW_ROWS:
        raise ValueError(f"Preview limit must be between 1 and {MAX_PREVIEW_ROWS}")
    with _connect() as con:
        row = con.execute(
            "SELECT storage_filename, format, row_count FROM foundry_datasets WHERE id=?",
            (dataset_id,),
        ).fetchone()
    if row is None:
        return None

    storage_dir = Path(DATASET_STORAGE_DIR).resolve()
    path = (storage_dir / row["storage_filename"]).resolve()
    if path.parent != storage_dir or not path.is_file():
        raise FileNotFoundError("Stored dataset file is unavailable")
    records, _, _, _ = _parse_dataset(path.read_bytes(), f".{row['format']}")
    return {
        "dataset_id": dataset_id,
        "row_count": row["row_count"],
        "limit": limit,
        "rows": records[:limit],
    }
