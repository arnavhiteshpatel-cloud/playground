# Decision log
Format: D-NNN — date — decision — rationale — alternatives rejected.

- D-001 — 2026-12-02 — Project lives in `/home/user/aesthetica` as its own tree, separate from the unrelated projects in the session repos. — Avoid modifying unrelated files.
- D-002 — 2026-12-02 — Native SwiftUI app + local Python analysis engine as a child process (JSON-RPC over stdio). — Engine must be computationally validated; this container has no Xcode, but Python/MediaPipe/OpenCV run identically on macOS arm64; UI compiled on GitHub macOS runners. Rejected: all-Swift engine (unvalidatable here; no supported MediaPipe macOS Swift SDK), web/Electron UI (not native), LLM-based analysis (prohibited as a foundation).
- D-003 — 2026-12-02 — Primary landmark model: MediaPipe Face Landmarker (478 3D points + 52 blendshapes + transform; Apache-2.0). Secondary models to be benchmarked (T15/T5) before inclusion; inclusion only if measurable benefit.
- D-004 — 2026-12-02 — Ground truth for photographic-distortion validation: renders of a CC-BY 3.0 textured head scan (Lee Perry-Smith, Infinite-Realities) via three.js in headless Chromium, with exact camera matrices; landmarks defined by back-projecting frontal MediaPipe detections onto the mesh. Limitation: one real identity (plus synthetic deformations), closed eyes.
- D-005 — 2026-12-02 — Landmark uncertainty from test-time augmentation (jittered/flipped crops) feeding Monte Carlo propagation to every measurement; corrections ship enabled only when validation shows error reduction.
