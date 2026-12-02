# Aesthetica: executive summary

Aesthetica is a personal, offline facial-analysis app for Apple Silicon Macs. It measures what a camera can see of
an adult face, says how sure it is, explains how the photo itself changes the result, and estimates how one named
rater panel would most likely have rated the face. This page summarises what was built, what was independently
checked, and what remains limited, as of 2026-12-02. The evidence behind every statement is in
[AUDIT.md](AUDIT.md).

## What was built

* **A SwiftUI macOS app** (Analyze, guided Capture, Library with comparison, Photo Lab, Style Lab, Encyclopedia,
  Settings) and **a Python analysis engine** that the app runs as a local child process (JSON-RPC over stdin and
  stdout).
* **Per photo:** 478 landmarks with test-time augmentation, head pose and camera model, a photo-quality report,
  and up to 108 measurements (proportions, angles, asymmetry, profile angles), each with an uncertainty interval,
  a reliability label and an evidence class, or "not measurable" with the reason.
* **Across photos and video:** a same-subject check, correlation-aware fusion, informative frame selection from a
  head-turn video, a silhouette-based profile module and a multi-view 3D fit.
* **An overall estimate** of where two rater panels (London and 3DSK, about 100 young adults per sex) would place
  the face: a likely value with an 80 % range, tier probabilities and the spread of individual raters. It is
  withheld whenever it cannot be given honestly.
* **Retake guidance** measured from the photo, **evidence-graded suggestions** ranked by optional preferences,
  **labelled simulations** (hair colour, glasses, facial hair, brows, makeup, educational warps), **exports** (PDF,
  HTML, JSON) with privacy options, **manual landmark correction** with recomputation, and an **offline
  encyclopedia** of 172 articles.
* **Methodology kept as data** in `registry/` (measurement definitions, models, recommendation rules, tiers,
  fitted parameters), a validation harness with rendered ground truth, and a decision log (D-001 to D-023).

## What works, and what was validated

Three independent validation rounds and two adversarial audits tested the engine on data its builders did not
tune on. The final round (v3) ended with **11 functions enabled, 10 limited and 2 disabled**.

| Area | Key result (held-out unless stated) |
|---|---|
| Landmark uncertainty | 95 % (2-SD) coverage 0.975 after calibration (raw test-time spread: 0.59) |
| Single-photo measurement intervals | 95 % coverage 0.87–0.98 across fresh view types |
| Head pose (with camera metadata) | Yaw error 0.8° up to 15° and 1.7° at 15–30° |
| Camera distance | Median error 0.7 % with trustworthy camera metadata; no number is given without it |
| Multi-photo fusion | Coverage 0.94; fused error 1.50 vs 1.78 for the typical single photo |
| Retake guidance | Targeted the introduced problem in 15 of 15 tests, and the error fell every time |
| Score stability | Degraded copies stayed inside the original interval; neutral vs smiling differed by a median 0.20 points |
| Overall estimate (methodology, held-out faces of the two panels) | r = 0.66 with the panel average (female 0.74, male 0.57); mean error 0.59 points; actual tier inside the shown range for about 95 % |
| Refusals | Profiles never measured as frontal; closed eyes never used for scale; simulations refused even as JPEG or screenshot copies (151 of 151, no real photo refused among 1,359) |
| Network isolation | The engine ran its self-test, a real analysis and a recompute inside the app's deny-network sandbox on GitHub's macOS machines |

The engine test suite has 688 tests, all passing on the final code (Linux, same library versions as the Mac install). The final Swift code, including the SwiftUI app, compiles on macOS and its 137 core tests pass; the final commits could not be run on GitHub's Apple Silicon machines (no runner capacity), where the last runs passed. The audits found and fixed,
among others: photos of different people being combined, a third-party library (MediaPipe) sending usage logs to
Google, the score rising when a photo was darkened, re-encoded simulations being analysed as real photos, and JSON
exports keeping landmark coordinates.

## What remains limited

* **The overall estimate describes two small studio panels, not a person.** About 100 faces per sex, mostly young
  and white, rated by mostly young online raters. A single rater agrees with the panel average only at
  r ≈ 0.52–0.61. There is no external validation on rated phone photos, and the fairness audit is inconclusive for
  small groups. Even with good photos, the 80 % range is about ±1.1–1.3 points.
* **Real-face accuracy is only partly validated.** Geometry was validated on renders of one head scan with exact
  ground truth; on real faces there is no metric ground truth, and the landmark model under-reports how faces
  differ (11 measurements are therefore never graded, 12 are interpreted with wider intervals).
* **Disabled:** all absolute millimetre values (one person's scale error is about 5.5 %).
* **Limited:** fusion when all photos share the same close-range distortion (coverage 0.86); head pose beyond 30°;
  the same-subject check across very different poses (often undecided) and for side profiles (not checked, with a
  warning); colour-cast handling (strong blue casts withheld, warm ones not); a hard side shadow can be reported as
  an object; reshaping filters (liquify) are not detected.
* **The app has not been used by a person on a real Mac.** It compiles and its engine connection passes tests on
  macOS build machines, but the screens, camera and 3D viewer have not been exercised interactively.
* **Privacy:** everything stays on the Mac and exports default to no photos, landmarks, metadata or file names.
  Files are not encrypted by the app (use FileVault), photo copies are kept until you delete them, and only the
  engine, not the app, is sandboxed.

## How to install and run

On an Apple Silicon Mac with macOS 14 or later, Xcode 16 or later, and Python 3.10–3.12 (or `uv`), from the project
folder:

```bash
scripts/install_engine.sh --selftest   # engine, packages and ~393 MB of verified models (the only network step)
scripts/build_app.sh                   # builds dist/Aesthetica.app
open dist/Aesthetica.app
```

Then check **Settings → Analysis engine**: it should say that the engine runs with network access denied. Full
steps and troubleshooting: [INSTALL.md](INSTALL.md); how to use and read the results: [USER_MANUAL.md](USER_MANUAL.md);
how to maintain and extend it: [MAINTENANCE.md](MAINTENANCE.md).

## Honest framing

Aesthetica is a careful measuring instrument with stated error bars, not a judge. Most of what changes a face in a
photo is the photo, and the report says so. The overall number is an estimate of one panel's average opinion of
studio photos, with a wide range; it is not a property of the person, not a population percentile and not a
target. Nothing in the app is medical, and it is meant for adults who have consented, for personal and
non-commercial use (decision D-010).
