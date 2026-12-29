# Performance observations

Measured on the first 0.3.0 M14 verification build with the saved sphere, a temporary API and USB forwarding. These are individual observations, not averages.

| Measurement | Result |
|---|---|
| Android cold launch total / wait | 5,868 ms / 5,896 ms |
| Saved GLB | 5,699,472 bytes |
| Viewer loader callback | 190 ms from load initiation, excludes network fetch and final display |
| Library process PSS / RSS | 231,417 / 298,329 kB |
| Fullscreen inspector PSS / RSS | 362,267 / 433,801 kB |
| USB reconnect to reported online | 2.91 seconds, including polling |
| Android gfxinfo sample | 1,662 frames, 399 janky (24.01 percent), p50 32 ms, p90 73 ms, p95 129 ms |
| Real text provider trial | Quota error after 12.62 seconds |

The gfxinfo sample includes startup and interactions. It is not a dedicated rotation FPS benchmark. High frame latency prompted a mobile DPR reduction from 1.15 maximum to 1.0. No improvement or thermal savings are claimed without comparative measurements. The stage uses demand rendering and suspends the render loop when the document is hidden. No completed fresh cloud generation, CUDA memory reading, thermal trace or sustained rotation FPS measurement was available.

## Final build sample

The delivered APK is 6,120,919 bytes. A second installation launched cold in 3,360 ms total and 3,369 ms wait. The GLB loader callback reported 127 ms on one return to Create. Fullscreen package PSS/RSS was 227,836/324,705 kB at one sample. During a 2.734-second injected one-finger rotation, the latest 120 distinct valid Android gfxinfo FrameCompleted samples spanned 1.999689653 seconds. 119 intervals divided by that span gives 59.51 completed app frames/s. This short sample is not a sustained WebGL FPS measurement. Differences between runs cannot be attributed solely to the DPR change.
