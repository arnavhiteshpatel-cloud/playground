# Project state (coordinator-maintained) — final as of 2026-12-02

Project: **Aesthetica** — local, offline facial aesthetics analysis app for macOS (Apple Silicon).
Code home: public repo `arnavhiteshpatel-cloud/playground`, folder `aesthetica/`, branch `claude/determined-ritchie-z0eaa9` (user's choice, D-006).

## Status
All planned workstreams are complete. See docs/EXECUTIVE_SUMMARY.md (what works / validated / limited), docs/AUDIT.md
(findings, fixes, open issues, confidence per subsystem), docs/TESTING_LOG.md (CI and validation milestones),
docs/DECISIONS.md (D-001..D-023).

| Team | Output | Status |
|---|---|---|
| T1 Community intelligence | research/community, registry/terminology.yaml, tier_frameworks.yaml, community_measurements.yaml | done; reviewed |
| T2 Science | research/science (146 sources, evidence registry, feature priors) | done; reviewed (34 corrections) |
| T3 Anatomy & measurement | registry/measurements.yaml (108), landmark_map.yaml, engine/aesthetica/measure (+recompute, geometry, attenuation) | done |
| T4 Competitors | research/competitors | done |
| T5/T6 Core engine | io, detect (TTA), geometry (pose/camera/iris/normalisation), pipeline, CLI, JSON-RPC server | done |
| T6 Photography research | research/photography (robustness spec) | done |
| T7 Quality & segmentation | engine/aesthetica/{quality,segment} | done (warp detection disabled; smoothing = info) |
| T8 Multi-view | video, fusion (+heterogeneity, same-subject check), reconstruct | done |
| T9 Methodology | engine/aesthetica/aesthetics, docs/METHODOLOGY.md, registry/aesthetic_model* | done (SigLIP+ridge, r=0.66) |
| T10 Improvement + T10b engines | registry/recommendations.yaml, observation vocab/mapping, guidance, recommend | done (real-face calibrated) |
| T11 Simulation | engine/aesthetica/simulate | done (7 features; robust detection) |
| T12/13 App & UX | app/ (SwiftUI + AestheticaCore), scripts, CI | done (final code compiles + 137 core tests pass on macOS CI; not used interactively) |
| T14 Performance | engine/tools/benchmark.py, perf.py, docs/PERFORMANCE.md | done (Apple Silicon numbers pending a CI run with runner capacity) |
| T15 Data/models/licensing | registry/datasets.yaml, models.yaml, GOVERNANCE.md | done |
| T16 Validation | validation/ (harness, v1–v3) | done |
| T17 Adversarial audit | research/reviews/adversarial_audit_v1/v2.md, tests/test_adversarial.py | done |
| Profile | engine/aesthetica/profile | done (plausibility gate) |
| Report & knowledge | engine/aesthetica/report, knowledge/ (172 articles) | done |
| Docs | README, docs/* | done |

## Known open items (see docs/AUDIT.md for the full list)
- The final commits have not run on Apple Silicon CI (hosted arm64 runners saturated; Intel macOS job green). Re-run the
  "Aesthetica macOS" workflow when capacity returns, or run `scripts/install_engine.sh --selftest` and `scripts/build_app.sh` on the M4.
- Not exercised by a person on a real Mac (screens, camera capture, 3D viewer); Vision pitch sign to confirm.
- Apple Silicon performance numbers + Core ML equivalence check: run `scripts/install_engine.sh` on the M4 (it runs `python -m aesthetica.perf calibrate --write`) and `engine/tools/benchmark.py`.
- Same-subject check: front-vs-¾ pairs often "unconfirmed"; profiles not checked (warning shown).
- Absolute mm measurements disabled (D-013); 11 low-gain measurements never graded.
- Minor doc nits: METHODOLOGY §5.1 photo-domain SD quoted 0.79 vs 0.57 in code; §7.1 scoreable-expression list; fusion/README pre-recalibration rates.

## Rules that remain binding for any future work
No runtime network; never infer sex or ethnicity; never persist embeddings; withheld-score rules; adiposity, symmetry and canthal tilt descriptive only; offensive terms never shown; corrections enabled only when validated; dataset images never committed (public repo).
