# Legacy Data Migration Plan — User Scoping Backfill

## Objective
Assign `user_id = '8fdf74cf-829e-4712-a22d-31a955ace5cf'` (the `pg_owner` account `test@polygen.local`) to all legacy `jobs` and `assets` rows with `NULL user_id`, so the owner can access them via the new scoped API.

## Evidence Base
| Table | Total | NULL `user_id` | Non-NULL `user_id` |
|-------|-------|----------------|---------------------|
| `jobs` | 1,989 | 1,980 | 9 (9 different users, all Dec 16) |
| `assets` | 1,733 | 1,733 | 0 |

**Assumption:** The 1,980 jobs and 1,733 assets (created Nov 30 – Dec 14) were generated while `test@polygen.local` was the only enrolled owner. This is *plausible but not proven* — the `user_id` column was added after these rows existed.

**Recommendation:** Confirm ownership before running. If unsure, run dry-run and inspect the affected IDs.

---

## Migration Script: `backend/migrate_legacy_user_id.py`

### Features
- **Safe backup**: Uses SQLite `.backup()` API (handles WAL mode correctly)
- **Dry-run mode**: Counts affected rows, shows sample IDs, no writes
- **Explicit confirmation**: Requires `--confirm` flag to execute
- **Transactional**: Single transaction for jobs + assets
- **Rollback data persisted**: Writes `migration_log.json` with:
  - Timestamp
  - Target `user_id`
  - List of `job.id` changed (1,980 IDs)
  - List of `asset.id` changed (1,733 IDs)
  - Original `user_id` value (always `NULL`)
- **Verification queries**: Post-migration checks

### Usage
```bash
cd backend
# Dry run (safe, no DB changes)
python migrate_legacy_user_id.py --dry-run

# Execute (requires explicit flag)
python migrate_legacy_user_id.py --confirm --owner-id 8fdf74cf-829e-4712-a22d-31a955ace5cf
```

### Backup
Creates `data/polygen.db.backup-YYYYMMDD-HHMMSS` — verified by:
```bash
sqlite3 data/polygen.db.backup-... "PRAGMA integrity_check;"
```

### Rollback
```bash
cd backend
python rollback_migration.py --log migration_log.json
```
Restores `user_id = NULL` ONLY for IDs recorded in the log.

---

## Verification Plan (Post-Migration)

### 1. API List Endpoints (Pagination-Aware)
```bash
# Jobs - page through all (API returns max 50)
curl -H "Authorization: Bearer <owner_token>" http://localhost:8000/api/jobs
# Should show 1,980 additional items across pages

# Assets - page through all (API returns max 100)
curl -H "Authorization: Bearer <owner_token>" http://localhost:8000/api/assets
# Should show 1,733 additional items across pages
```

### 2. Individual Download Test
Pick 3–5 old asset IDs from the API list, verify download:
```bash
curl -H "Authorization: Bearer <owner_token>" \
  http://localhost:8000/api/assets/<asset_id>/download \
  -o test.glb
# Should return 200 OK with GLB content (not 404/403)
```

### 3. Browser Manual Check
1. Sign in as `test@polygen.local` (owner)
2. Navigate to **Asset Library** → verify list loads (check total count)
3. Navigate to **Create → History** → verify job list loads
4. Click **Download** on 3–5 old assets → verify `.glb` files download

### 4. Cross-User Isolation Test (if another user exists)
1. Sign in as a different user (or create one)
2. Verify their `/api/jobs` and `/api/assets` return **empty** (not the owner's data)
3. Verify they cannot download owner's asset IDs (404)

---

## Approval Checklist

Before running on the real database, confirm:

- [ ] You are the sole user of `test@polygen.local` (the `pg_owner`)
- [ ] You accept that 1,980 jobs and 1,733 assets will become visible to this account
- [ ] You have verified the backup path is writable
- [ ] You understand rollback restores `NULL` only for the exact IDs changed
- [ ] You have run `--dry-run` and reviewed the counts

---

## Files Created
- `backend/migrate_legacy_user_id.py` — main migration script
- `backend/rollback_migration.py` — rollback using migration log
- `backend/migration_log.json` — created after successful migration (not committed)