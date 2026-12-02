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
