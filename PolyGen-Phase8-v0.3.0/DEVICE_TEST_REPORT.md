# Samsung Galaxy M14 test report

Device SM-M146B, Android 15 API 35, 1080x2408 display, reported memory 5,583,068 kB, 31G free on data, Mali-G68 / OpenGL ES 3.2. ADB authorized. Targeted the standard com.polygen.studio package only. The installed .usb edition was left alone. No security setting changes, uninstall, data clearing or production account use.

These physical checks used a real device with ADB and its debuggable WebView. The test harness temporarily directed the WebView to a loopback-only MFA server without overwriting the original saved server. The signed-in account, code and database were disposable. No credentials were captured. The detailed workflow run was on the first build of 0.3.0, before the final palette, navigation and camera refinements. See the final-build notes below for repeat checks.

| # | Workflow | Observed result |
|---|---|---|
| 01 | Update | Same-signer install -r succeeded over 0.2.0. |
| 02 | Cold startup | Android reported COLD and status OK. |
| 03 | Splash | Native splash resources and activity launch verified. First-frame appearance unmeasured. |
| 04 | Owner login | Passed with an isolated newly enrolled owner. |
| 05 | Authenticator | Valid time-based code accepted by real API. Manual authenticator app interaction not tested. |
| 06 | Session | Stayed signed in across WebView reload and background/resume. |
| 07 | Text | One real submission reached the isolated API. Provider deliberately unconfigured there. Error displayed. |
| 08 | Image selection | Public coffee image passed through the WebView file control. Manual gallery/camera pending. |
| 09 | Preprocessing | Preview decoded at 600x400. Backend validated PNG. |
| 10 | Job state | Observed running and failed states. History retained two jobs. Retry preparation worked. |
| 11 | Model | Rendered real prior red sphere GLB in the physical GPU canvas. |
| 12 | Touch | Injected one- and two-finger events on physical WebView. Rotation, pinch and pan changed the rendered canvas. Fullscreen covered the viewport. Reset, wireframe and solid exercised. |
| 13 | Inspector | Library showed triangle, vertex, watertightness and component counts. |
| 14 | Download | System document picker opened. Native callback reported Model saved. No inspection of personal files. |
| 15 | Library | Saved asset persisted and reopened successfully. |
| 16 | Foundry | Loaded on the phone, returned to Create via Back. |
| 17 | Offline | Removed only the test USB reverse mapping. Offline state retained both job rows. |
| 18 | Recovery | Online state returned automatically after restoring the mapping. |
| 19 | Back | Closed fullscreen and returned from Foundry to Create. |
| 20 | Lifecycle | Observed hidden and resumed with same two jobs and model. |
| 21 | Orientation | Physical landscape transition unverified. No system rotation setting changed. |
| 22 | Memory | Sampled package PSS and RSS. See performance report. |
| 23 | Restart | Cold start tested. WebView session intentionally tab-scoped. No claim of durable sign-in across process death. |
| 24 | Logout | Returned to MFA sign-in. |
| 25 | Stability | Package exit history had zero matching crash/ANR reasons at inspection. Limited session only. |

The live provider trial from the PC was separately rejected for quota. No mock or saved mesh counted as a new generation. The phone's system picker and personal content were excluded from screenshots.

## Final APK repeat checks

The delivered APK was installed with a second same-signer update. Android reported COLD and 3,360 ms total. Repeated MFA login, loaded two previous job records and the same saved asset, visited Library and Foundry, exercised the view presets, grid, axes, clay/original material, fullscreen, rotation and reset. Screenshots in this directory are cropped to the app area with the temporary account identifier hidden. The device floating accessibility control was left unchanged.
