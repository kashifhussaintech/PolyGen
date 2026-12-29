# PolyGen 0.3.0 verification

Run against private temporary databases and isolated copies. No hosted deployment. The four pre-fix mesh regressions failed on the baseline and passed after repair.

| Suite | Passed | Skipped |
|---|---:|---:|
| FastAPI pytest including five new regression cases | 168 | 0 |
| Worker pytest | 20 | 0 |
| Vitest | 45 | 0 |
| Android USB unit tests | 10 | 0 |
| Playwright Chromium desktop, 320 and 390 profiles | 90 | 3 |
| Total | 333 | 3 |

There were no failures in the final runs. The original 60 Playwright skips were 18 UI checks and one release navigation check across three profiles, plus a gated submission on each profile. Updated tests now use scoped local fixtures for layout, hash navigation, an actual notice dismissal and an enabled focus target. Release navigation uses the existing isolated Vite server. The only remaining three skips are the live submission cases. The cloud endpoint was tested separately. Fixture geometry validates UI behavior only.

## Website

A 403 on form login was reproduced. A temporary same-origin browser test passed before the approved login-only policy change. The real website check then passed at 320, 390, 768 and 1440 px, including the 303 login redirect, public pages behind the website gate, navigation to an unknown route, demo interaction, consent validation and local submission. Monitor returned 200 for the homepage redirect flow, health and robots. Regression coverage checks same-origin policy on the login page and no-referrer elsewhere. Foreign, null and downgraded origins remain rejected.

## Build and security

The production Vite build, Capacitor sync, Android assembleDebug, processReleaseMainManifest and compileReleaseJavaWithJavac succeeded. Release compilation is not a release signing or distribution test. Both merged manifests disable backup and global cleartext. Only the debug resource overlay permits loopback HTTP. The release manifest is not debuggable. The APK declared internet and its internal receiver permission, with no broad storage permission. The installed standard signer matched the update before both installs.

The final APK passed ZIP CRC checks across 461 entries. DEX, manifest and bundled frontend were present. Pattern checks found no credential filenames or matching private key, AWS access ID, Stripe live or Hugging Face token strings. Scans cannot prove the absence of every secret. Debug WebView inspection is enabled only in debuggable native builds.

## Physical testing

See DEVICE_TEST_REPORT.md and PERFORMANCE_REPORT.md. The USB utility unit tests are counted separately from hands-on evidence. The physical phone used the genuine prior GLB, not fixture geometry.
