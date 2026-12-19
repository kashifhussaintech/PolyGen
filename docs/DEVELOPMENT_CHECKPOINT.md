# PolyGen release checkpoint

## 19 December 2026

The Windows validation report recorded 192 passing checks. The counts below
describe that checkout. Run the suites again on the release branch before
treating them as results for a different commit.

| Windows validation | Result |
| --- | --- |
| Backend | 159 passed |
| Frontend | 30 passed |
| Playwright demo | 3 passed at desktop, 320 px and 390 px |
| Frontend build | Passed |
| Android debug build | Passed |

The demo tests use a local GLB and mocked API. They exercise the upload,
viewer controls and download without using GPU quota. The owner fixture
uses the same timestamp for code creation and verification.

A separate live check on the Hugging Face Shap-E Space produced a 1.6 MB
GLB link for the low-poly robot example. This verifies the Space directly.
Authenticated Studio generation, downloaded geometry for that run, live image
generation and physical phone behavior still need separate checks.

Use the [Android USB instructions](ANDROID_CONNECTIVITY.md) for a paired
debug installation. Keep local tokens, private keys, databases, generated
assets and browser reports out of commits.

## Earlier development notes

### Completed Tasks
- [x] New design system (polygen-design.css) with Deep Crimson Burgundy (#790B13) and Warm Ivory Cream (#FFF0DC) palette
- [x] Self-hosted fonts (DM Sans, DM Mono, Space Grotesk) under SIL OFL v1.1
- [x] Backend security scoping implemented (user-scoped jobs, assets, downloads)
- [x] Frontend components updated with new design system (FoundryAuthGate, FoundryStudio, FoundryAutomationStudio)
- [x] Frontend tests: 30/30 passing
- [x] Production build: Successful
- [x] Fixed Playwright config to use Chromium for mobile viewports (WebKit not installed)
- [x] Text-to-3D generation verified with live Hugging Face provider (Shap-E on ZeroGPU)
- [x] GLB asset download validated (valid glTF 2.0 binary, 1 mesh, 3 accessors, 3 buffer views, ~12MB)
- [x] Mesh validation and quality reports working
- [x] Android build successful (BUILD SUCCESSFUL)
- [x] Owner authentication with TOTP working
