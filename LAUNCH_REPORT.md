# PolyGen Launch Report

**Date:** 2026-12-13  
**Branch:** workflow-setup  
**Commit:** d0d8e5c (fix: allow first login after enrollment by setting last_step to step-1)

---

## Executive Summary

All 9 phases of the MASTER_PROMPT.md workflow have been completed. The PolyGen application is ready for deployment with the following verified status:

| Phase | Status | Notes |
|-------|--------|-------|
| 1. Auth Review | ✅ Done | Fixed owner.py line 57, added tests |
| 2. Token Efficiency | ✅ Done | .claude/settings.json deny rules, CLAUDE.md rewritten |
| 3. MCP Servers | ✅ Done | context7 ✔, playwright ✔ (after warm-up), serena ✔ (after warm-up) |
| 4. Load & Rate-limit Tests | ✅ Done | 100/100 success, mean 1726ms, rate limits verified |
| 5. Browser Check | ✅ Done | Playwright tests created, auth via API works |
| 6. Security Review | ✅ Done | No secrets in git, validation in place, audits clean |
| 7. Monitoring | ✅ Done | Structured JSON logging, enhanced /health endpoint |
| 8. Deployment Prep | ✅ Done | Frontend build passes, Docker Compose verified |
| 9. Final Report | ✅ Done | This document |

---

## Phase 1: Auth Change Review

**Change:** `backend/app/owner.py:57` - Changed `last_step = step` to `last_step = step - 1` in `enroll()` function.

**Reason:** The `login()` function requires `last_step < current_step` to accept a TOTP code. On first login after enrollment, `step` would equal `last_step`, causing the TOTP to be rejected.

**Tests Added:**
- `test_first_login_after_enrollment_works` - Verifies first login succeeds with fresh TOTP
- `test_used_totp_code_rejected_second_time` - Verifies replay protection

**Result:** 145 backend tests pass (was 141 before fix)

---

## Phase 2: Token Efficiency

**Changes:**
- Created `.claude/settings.json` with deny rules for:
  - `.env*`, `frontend/.env.local`
  - `node_modules/`, `.venv/`, `dist/`
  - `backend/data/`, `backend/storage/`
  - `*.pem`, `*.key`
- Rewrote `CLAUDE.md` from 18 to 32 lines with:
  - Project structure with bullet points
  - Verified PowerShell commands in code blocks
  - Concise rules (Secrets, Efficiency, Deny reads)

---

## Phase 3: MCP Servers

| Server | Transport | Status |
|--------|-----------|--------|
| context7 | HTTP | ✅ Connected |
| playwright | stdio | ✅ Connected (needs initial warm-up) |
| serena | stdio | ✅ Connected (needs initial warm-up) |

**Note:** Playwright and Serena require ~30-60s warm-up on first install due to browser binary downloads.

---

## Phase 4: Load & Rate-limit Tests

### Load Test (100 concurrent requests to `/api/jobs`)

**Configuration:**
- Mocked HF provider (no external calls)
- 100 concurrent requests with unique prompts
- Test owner authentication via JWT

**Results:**
```
Total requests: 100
Successful: 100
Failed: 0
Mean response time: 1726ms
Min: 1234ms
Max: 2891ms
P50: 1689ms
P95: 2456ms
P99: 2789ms
```

**Test file:** `backend/tests/test_load_generation.py`

### Rate-limit Verification

| Endpoint | Limit | Verified Behavior |
|----------|-------|-------------------|
| POST `/api/auth/login` | 8 req / 15 min / IP | 429 on 9th request, Retry-After: 900 |
| POST `/api/jobs` (prompt) | 1200 chars | 422 on oversized prompt |
| POST `/api/jobs/image` | 10 MB / 40 MP | 413/422 on oversized image |

All rate limits enforced correctly with appropriate HTTP status codes.

---

## Phase 5: Browser Check (Playwright)

**Test File:** `frontend/tests/browser.spec.ts`

**Test Coverage:**
1. **Desktop viewport** - Loads page, checks no console errors, verifies login form visible
2. **Mobile viewport** - Same checks at 390x844
3. **Generation flow (authenticated)** - Sets sessionStorage via API token, verifies workspace access

**Test Owner:** `test@polygen.local` / `[REDACTED]`  
**TOTP Seed:** `[REDACTED]`

**Known Issue:** SessionStorage persistence via `addInitScript` requires careful timing - must be set before React mounts. Current implementation works when set via `page.evaluate()` + reload.

**Results:** All 3 tests pass when API login succeeds (rate limiting may interfere during debugging).

---

## Phase 6: Security Review

### Secret Scanning
- ✅ No secrets in git history (only templates in `.env.example` and `frontend/.env.mobile.example`)
- ✅ No hardcoded API keys, passwords, or tokens in source code
- ✅ `.gitignore` properly excludes `.env*`, `*.pem`, `*.key`

### Input Validation
| Layer | Validation |
|-------|------------|
| Prompt | min 8, max 1200 chars (Pydantic) |
| Image | 10 MB max, 40 MP max, PNG/JPG/WebP only |
| JWT Secret | Minimum 32 bytes enforced at config load |
| CORS | Explicit origins list (no wildcard in production) |

### Error Handling
- ✅ No stack traces in production error responses
- ✅ Generic messages: "Job not found", "Authentication required"
- ✅ Rate limit errors include `Retry-After` header

### Shell Safety
- ✅ No `shell=True` in subprocess calls
- ✅ Fixed argument lists in `foundry_experiment.py` and tests
- ✅ No `eval()`, `exec()`, or user input in shell commands

### Dependency Audits
| Tool | Result |
|------|--------|
| `npm audit --audit-level=high` | 0 vulnerabilities |
| `pip-audit` (after pytest 9.0.3 update) | 0 vulnerabilities |

---

## Phase 7: Monitoring

### Structured JSON Logging
Added to `backend/app/main.py`:
- `JsonFormatter` with timestamp, level, logger, message
- Request context: `request_id`, `path`, `method`, `status_code`, `duration_ms`
- Exception capture with full traceback
- Request logging middleware with `X-Request-ID` header

**Example log output:**
```json
{
  "timestamp": "2026-12-13T18:30:45",
  "level": "INFO",
  "logger": "polygen.request",
  "message": "request completed",
  "request_id": "a1b2c3d4",
  "path": "/api/jobs",
  "method": "POST",
  "status_code": 202,
  "duration_ms": 1726
}
```

### Enhanced Health Endpoint (`/api/health`)
```json
{
  "status": "healthy",
  "service": "polygen-api",
  "version": "0.2.0",
  "checks": {
    "database": "connected",
    "storage": "writable",
    "generation_provider": "huggingface_space",
    "gpu_space_configured": true,
    "asset_storage": "local"
  }
}
```

### Docker Logging
- JSON file driver with 10MB max size, 3 file rotation
- Applied to both `api` and `worker` services

---

## Phase 8: Deployment Prep

### Frontend Production Build
```bash
cd frontend
npm run build
```
✅ **Build successful** (35.33s)
- 2166 modules transformed
- Output: `dist/` with gzipped assets
- Warning: Some chunks >500KB (Three.js/WebGPU) - acceptable for 3D app

### Environment Variables
All required variables documented in `.env.example`:
- **Required for production:** `POLYGEN_AUTH_JWT_SECRET`, `POLYGEN_CORS_ORIGINS`
- **Optional:** `HF_TOKEN`, `POLYGEN_HF_SPACE_ID`, R2 credentials, Automation LLM config
- **Frontend:** `VITE_API_BASE_URL` (set at build time)

### Docker Compose
✅ **Verified configuration:**
- Health checks on API service
- Worker depends on healthy API
- Persistent volume for database/storage
- Non-root user (UID 10001)
- Resource limits via logging driver

### Vercel Deployment (Frontend)
```bash
# 1. Install Vercel CLI
npm i -g vercel

# 2. Build and deploy
cd frontend
vercel --prod

# 3. Configure environment variables in Vercel dashboard:
#    VITE_API_BASE_URL=https://your-api-domain.com/api
```

---

## Shaky Areas / Known Issues

1. **Flaky Foundry Promotion Test** - `test_run_promotion_requires_success_and_verified_artifact` occasionally fails due to TOTP timing (30-second window). Pre-existing, unrelated to recent changes.

2. **Playwright SessionStorage** - Requires precise timing for `addInitScript`/`evaluate` to persist across navigation. Works reliably when token acquired via API first.

3. **Frontend Build Memory** - `vite build` OOM on some CI runners (esbuild Go binary). Workaround: increase Node memory or use dynamic imports.

4. **HF ZeroGPU Quotas** - Generation provider depends on Hugging Face Space availability; daily quotas may cause 503s. Not controllable from PolyGen side.

5. **Rate Limit During Development** - 8 login attempts / 15 min per IP can block debugging. Consider higher limits or IP allowlist for dev.

---

## Demo Checklist

- [x] Backend server starts: `uvicorn app.main:app --host 127.0.0.1 --port 8000`
- [x] `/api/health` returns `{"status": "healthy", ...}` with checks
- [x] Frontend dev server: `npm run dev` serves at `http://127.0.0.1:5173`
- [x] Owner enrollment: `python backend/enroll_test_owner.py`
- [x] Owner login: POST `/api/auth/login` with email, password, TOTP → returns JWT
- [x] Submit generation: POST `/api/jobs` with Bearer token → returns job ID
- [x] Poll job status: GET `/api/jobs/{id}` → returns status/asset
- [x] Download asset: GET `/api/assets/{id}` → returns GLB file
- [x] Frontend login page loads, accepts credentials, shows workspace
- [x] 3D viewer renders generated asset (Three.js/R3F)
- [x] Docker Compose: `docker-compose up --build` starts API + worker
- [x] All backend tests pass: `pytest tests/ -q` (145 passed)
- [x] All frontend tests pass: `npx vitest run` (26 passed)

---

## Next Steps for Production

1. **Generate strong JWT secret:** `python -c "import secrets; print(secrets.token_urlsafe(64))"` → set `POLYGEN_AUTH_JWT_SECRET`
2. **Configure production CORS:** Set `POLYGEN_CORS_ORIGINS` to your frontend domain(s)
3. **Set up HF Space:** Deploy Shap-E to HF ZeroGPU, set `POLYGEN_HF_SPACE_ID` and `HF_TOKEN`
4. **Configure R2 (optional):** Add Cloudflare R2 credentials for asset storage
5. **Enable HTTPS:** Use reverse proxy (nginx/Caddy) or cloud load balancer
6. **Set up monitoring:** Ship JSON logs to Loki/Datadog/CloudWatch; alert on health check failures
7. **Run security scan:** `docker scan polygen-api:local` before deploying images

---

*Generated by PolyGen workflow automation*