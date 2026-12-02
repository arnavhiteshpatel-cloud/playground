# Testing log

## 2026-12-02 — First macOS CI results (GitHub-hosted macos-latest, Apple Silicon; Xcode 26.6, Swift 6.3.3)
- Run 46806885153: Swift release build failed on 1 error (VNFaceObservation.faceCaptureQuality is Float? in current SDK) — fixed.
- Run 46808255588 (https://github.com/arnavhiteshpatel-cloud/playground/actions/runs/46808255588):
  - Swift app job: **success** — release build, AestheticaCore tests, Aesthetica.app assembly, Info.plist lint, codesign --verify --deep --strict, artifact Aesthetica.zip (3.4 MB).
  - Engine job: install_engine.sh on macOS arm64 **success** (4 MediaPipe models SHA-256 verified); `python -m aesthetica selftest` **success**; Swift↔engine JSON-RPC integration tests **2/2 passed**; pytest 351 passed / 11 failed / 23 skipped — 9 failures in test_geometry (core team mid-rewrite applying validation fixes at snapshot time), 2 in test_report (pypdf missing from dev extras → added to pyproject).
- Linux container: engine suite 248 passed earlier in the day; AestheticaCore 90/93 (3 env-gated skips).
