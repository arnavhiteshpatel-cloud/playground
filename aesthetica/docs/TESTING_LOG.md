# Testing log

## 2026-12-02 — First macOS CI results (GitHub-hosted macos-latest, Apple Silicon; Xcode 26.6, Swift 6.3.3)
- Run 46806885153: Swift release build failed on 1 error (VNFaceObservation.faceCaptureQuality is Float? in current SDK) — fixed.
- Run 46808255588 (https://github.com/arnavhiteshpatel-cloud/playground/actions/runs/46808255588):
  - Swift app job: **success** — release build, AestheticaCore tests, Aesthetica.app assembly, Info.plist lint, codesign --verify --deep --strict, artifact Aesthetica.zip (3.4 MB).
  - Engine job: install_engine.sh on macOS arm64 **success** (4 MediaPipe models SHA-256 verified); `python -m aesthetica selftest` **success**; Swift↔engine JSON-RPC integration tests **2/2 passed**; pytest 351 passed / 11 failed / 23 skipped — 9 failures in test_geometry (core team mid-rewrite applying validation fixes at snapshot time), 2 in test_report (pypdf missing from dev extras → added to pyproject).
- Linux container: engine suite 248 passed earlier in the day; AestheticaCore 90/93 (3 env-gated skips).

## 2026-12-02 05:38 UTC — macOS CI fully green (run 46818144974)
https://github.com/arnavhiteshpatel-cloud/playground/actions/runs/46818144974 — Swift app job success (release build, core tests, .app bundle, codesign verify); engine job success: install_engine.sh (5 runtime models SHA-256 verified incl. SigLIP), pytest **444 passed, 0 failed, 16 skipped** (skips = tests needing git-ignored local datasets/renders), selftest PASS, Swift↔engine JSON-RPC integration 2/2 PASS.
Local (Linux): non-editable install via scripts/install_engine.sh → selftest PASS, analyze PASS (score with interval), PDF export PASS (20 pages).

## 2026-12-02 ~07:00 UTC — same-subject check (D-020)
London pairwise (in-sample): frontal–frontal FRR 2.9% / FAR 6.5%; frontal–¾ FRR 1.5% / FAR 24.6%; ¾–¾ 2.9% / 6.5%. Sets: two people separated 97/102; intruder excluded 98/102; single person kept together 99/102. Video identity cut at 5.0 s detected at 5.2 s; 0 false splits on 4 single-person clips. Limitation: a safeguard against accidental mix-ups, not a guarantee (documented in fusion/README and result limitations).

## 2026-12-02 ~07:40 UTC — macOS network-isolation verified (run 46831115085, engine job)
On GitHub macOS (Apple Silicon): pytest 622 passed / 0 failed; engine launched under `sandbox-exec (deny network*)`: selftest PASS, real analyze PASS (complete, 108 measurements, 23 attenuated flags), manual-landmark recompute PASS (44 measurements changed); Swift `EngineIntegrationTests.testEngineRunsWithNetworkDenied` PASS. Swift app job not acquired by a runner (capacity) → re-run requested.

## 2026-12-02 — Independent validation v3 (final; validation/results/engine_validation_v3.md)
Fresh held-out set heldout_v3 (200 views) + London subjects outside calibration. ENABLE 11 / LIMIT 10 / DISABLE 2.
Fusion coverage 0.944 (fused err 1.50 vs single 1.78); degraded copies stay inside original score interval (median shift ≤0.30; darkening ≈0); neutral vs smile median 0.20, within interval; all ¾ views withheld; attenuation flags complete and respected (fix applied for region-position leak, regression test added); recompute: only dependent measurements change, original untouched, revert reproduces; landmark SD coverage 0.975; distance w/ EXIF median +0.7% (coverage 1.00); stale EXIF 5/5; profile routing 0/9 frontal; retake loop 15/15 targeted, error fell every time.
LIMIT: shared close-range bias coverage 0.866/0.855; same-subject front-vs-¾ often "unconfirmed" (22% different-person pairs kept); pose roll coverage 0.72 at 35–53°; 35–53° exclusion 37/43; strong blue cast always withheld, warm cast never; hard side shadow occasionally reported as an occluding object (3/15).
DISABLE: absolute mm (D-013); grading of strongly attenuated measures.

## 2026-12-02 ~10:45 UTC — Intel macOS compile job (run 46863049915) found a real bug
The hosted Apple Silicon queue cancelled five consecutive attempts unstarted ("not acquired by Runner"), so a
`macos-15-intel` job (release build + core tests) was added. It compiled everything (Xcode 26.3) and ran 137 core
tests: 136 passed, 1 failed — `VideoLocationTests.testStripsLocationLosslessly`: the stripped library copy failed
its own verification. Cause: location items were tracked by object identity across two reads of `asset.metadata`,
which returns fresh `AVMetadataItem` instances, so nothing was removed; and items set through
`AVAssetExportSession.metadata` bypass `metadataItemFilter`. The app had fallen back to a plain copy and warned the
user, so no silent leak, but stripping never worked. Fixed: items are classified by content; the verification
failure message now names the track count and any location items left.
Re-run on the fix (run 46864372060, Intel job): release build of all targets incl. the SwiftUI app, 137 core tests,
**0 failures** (4 env-gated skips); `testStripsLocationLosslessly` passes — location removed, duration and
total sample bytes unchanged (no re-encoding).

## 2026-12-02 ~11:00–13:00 UTC — final state
- Apple Silicon (`macos-latest`) jobs: 13 consecutive attempts across runs 46852035277, 46863049915 and 46864372060
  were cancelled unstarted ("The job was not acquired by Runner of type hosted even after multiple attempts";
  GitHub notice: capacity constraints on macOS arm64). The final commits therefore have no Apple Silicon run.
- Engine on the final code, Linux, MediaPipe 1.2.3 / ONNX Runtime 1.32.0 / OpenCV 5.1.0 (the versions the Mac
  installer resolves; Intel-Mac wheels stop at MediaPipe 0.10.21 / ONNX Runtime 1.23.2, so an Intel engine job
  would test a different stack and was not added): 684 passed, 3 skipped, 1 failed — the committed knowledge
  index was stale after these doc edits; rebuilt with `scripts/build_knowledge.py`, test re-run passes.
