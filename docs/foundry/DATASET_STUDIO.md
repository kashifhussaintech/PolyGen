# PolyGen AI Model Foundry — Dataset Studio

Dataset Studio adds persistent dataset intake and inspection for CSV, JSON and JSONL files. It does not launch training jobs; execution belongs to the separate training-engine milestone.

## API

- POST /api/foundry/datasets: multipart upload with required project_id, optional model_id, and file.
- GET /api/foundry/datasets?project_id=...: list registered datasets.
- GET /api/foundry/datasets/{dataset_id}: retrieve metadata, schema and validation report.
- GET /api/foundry/datasets/{dataset_id}/preview?limit=20: bounded preview (1–100 rows).

## Validation and limits

- CSV, JSON (array of objects) and JSONL (one object per non-empty line).
- UTF-8 input, including UTF-8 BOM.
- 20 MiB upload, 100,000 rows and 1,000 columns maximum.
- UUID-generated storage filenames; original client filenames are metadata only and are never used as filesystem paths.
- Schema includes inferred value types and missing-value counts.
- Missing and duplicate rows are reported as review warnings.
- File data is not written to application logs. Preview routes return data only when explicitly requested.

Dataset files are stored under backend/storage/datasets by default. The existing generation asset directory and 3D upload routes are unchanged.

## Local verification

From the repository root, run:

```powershell
Set-Location .\backend
& ".\.venv311\Scripts\python.exe" -m pytest tests/test_foundry.py tests/test_foundry_datasets.py -q
```

This endpoint is part of the current development API. Do not expose it to untrusted users or production traffic until the application authentication and authorization layer is implemented and verified.
