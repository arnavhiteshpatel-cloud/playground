# Project state (coordinator-maintained)

Project: **Aesthetica** — local, offline facial aesthetics analysis app for macOS (Apple Silicon).
Started: 2026-12-02. Deadline for Claude-assisted work: 2026-12-05.

## Environment facts (verified 2026-12-02)
- Development container: Linux x86_64, 4 cores, 15 GB RAM, no GPU, no Xcode/Swift. Python 3.12 venv at `.venv` (mediapipe 1.2.3, opencv 5.1, numpy 2.5).
- Target: user's Apple Silicon M4 Mac (not attached to this session; exact model/RAM unknown).
- Network: pypi, huggingface, storage.googleapis.com (MediaPipe models), raw.githubusercontent.com, OpenAlex, Semantic Scholar, PMC, reddit reachable. looksmax.org returns 403. web.archive.org timed out once.

## Team / workstream registry
| Team | Scope | Output dir | Status |
|---|---|---|---|
| T1 Community intelligence | looksmaxxing methods, terminology, tiers | research/community, registry/terminology.yaml, registry/tier_frameworks.yaml, registry/community_measurements.yaml | done (210 sources, 109 terms, 34 metrics) |
| T2 Scientific research | attractiveness literature, evidence grading | research/science | done (146 sources, 63 findings, 19 feature priors); under independent review |
| T4 Competitive intelligence | existing products | research/competitors | done (44 products, 77 sources) |
| T6 Photography & optics (research) | perspective, pose, lighting, capture protocols | research/photography | done (82 sources, robustness spec) |
| T10 Improvement & encyclopedia | grooming/styling/photo evidence, recommendation registry | research/improvement, registry/recommendations.yaml | done (128 rules, 120 obs keys, 18 articles, 148 sources) |
| T15 Data, models, licensing | datasets, model licenses, provenance, privacy | research/datasets_models, registry/models.yaml, registry/datasets.yaml | done (London + 3DSK adult rating sets downloaded; SCUT excluded: minors) |
| T16a Validation harness (independent) | GT renders of CC-BY head scan, degradations, experiment suites, baselines | validation/ | done → now T16b: validating engine corrections (held-out + London real faces) |
| T5/T6 Core engine | io, detect (+TTA), geometry (camera/pose/iris/frontalization), pipeline, CLI, JSON-RPC server | engine/aesthetica/{io,detect,geometry}, pipeline.py, cli.py, server.py | done (100 tests) |
| T7 Quality & segmentation | per-issue detection, per-region reliability, segmentation | engine/aesthetica/{quality,segment} | running |
| T3 Anatomy & measurement | anatomy research, landmark map, measurement registry, measure module | registry/measurements.yaml, registry/landmark_map.yaml, engine/aesthetica/measure, research/anatomy | done (94 measurements, 127 tests) |
| T12/T13 App & UX | SwiftUI app, AestheticaCore, build/install scripts, macOS CI workflow | app/, scripts/, .github/workflows/macos.yml | running |

| T9 Aesthetic methodology | candidate methods, calibration on London/3DSK, scoring, tiers | engine/aesthetica/aesthetics, docs/METHODOLOGY.md, research/methodology | running |
| Multi-view (T8 + video/fusion) | video selection, fusion, 3D mesh + multiview refinement | engine/aesthetica/{video,fusion,reconstruct} | done (64 tests) |
| Profile analysis | lateral silhouette landmarks + profile measurements | engine/aesthetica/profile, research/profile | done (0.2–0.7 mm key landmarks on renders; 13 tests) |
| T11 Simulation | hair colour, glasses, facial hair, brows, educational warps | engine/aesthetica/simulate, research/simulation | done (7 features shipped; full beard/beard removal/haircuts not shipped) |
| Report & knowledge | PDF/HTML/JSON export, offline knowledge base | engine/aesthetica/report, knowledge/ | done (153 articles, 473 sources, 25 tests) |
| Reviewer wave 1 | independent challenge of T1/T4/T6/T10/T15 | research/reviews/ | running |
| T10b Guidance & recommendation engine | retake guidance, observation mapping, rule engine, audit | engine/aesthetica/{guidance,recommend}, registry/observation_mapping.yaml | done (real-face calibration running) |

## Pending workstreams (start when dependencies land)
- T9 Aesthetic methodology (needs T1, T2, T3, T15 datasets) → engine/aesthetica/aesthetics, docs/METHODOLOGY.md
- T10b Recommendation engine + guidance (needs T10 registry, T6 spec, T7 issues)
- Report/PDF export; fusion + video; 3D reconstruction; simulation (T11); performance (T14)
- Research reviewers (independent challenge of T1/T2/T6/T10 conclusions)
- T17 adversarial audit; T16b validation experiments of engine corrections

## Rules for all agents
- Do NOT run git commands (coordinator commits).
- Write only inside your assigned paths.
- Never fabricate sources, numbers, or results. Every citation must be something you actually located.
- Save work incrementally so another agent can resume.

## Integration TODO (coordinator)
- [x] Original inputs: the app LibraryStore copies them to `<analysis_dir>/inputs/<original name>`; report/images.py resolves `inputs/<source_name>` (CLI runs fall back to the annotated image).
- [ ] Rebuild knowledge base (`scripts/build_knowledge.py`) after science/registry/methodology changes; `--check` in CI.
- [ ] Wire aesthetics.assess() result into report (pending methodology team).
- [ ] Wire profile.analyze_profile() for lateral inputs (core team routing profile-classified inputs).
- [ ] Re-run independent validation after core/measure fixes (iris ÷1.06, SD inflation, envelope) — incl. absolute scale re-check (D-013).
- [ ] Quality: warp detector redesign-or-disable; smoothing FP on real photos (in progress).
- [x] App: first green macOS build (run 46808255588). Remaining: Vision pitch sign on a real Mac (user check).
- [x] pyproject package-data (thresholds/policies/calibration shipped in wheels) — verified via `uv build --wheel`.
- [x] End-to-end NON-editable install (scripts/install_engine.sh without --dev into a fresh home): selftest PASS, analyze (score 5.7 [4.1,7.0]) PASS, PDF export (20 pages) PASS — 2026-12-02. Dependency fix: opencv-contrib-python (MediaPipe's own) instead of a second cv2 distribution.
- [ ] Merge profile team's 14 proposed registry ids (research/profile/proposed_registry_entries.yaml) — measurement team.
- [ ] Profile gate for 60–75° views (not refused today).
- [ ] VALIDATION v2: landmark "gain" calibration — MediaPipe compresses individual shape differences (sim team: +8% nose-width warp detected as +1–7%; chin height ~0; validation v1: jaw differences 35–84% captured). Measure per-measurement gain with known warps on real London faces + harness identities; report, and either correct (if stable) or widen uncertainty / downgrade affected measurements.
- [ ] App Style Lab: read `simulate` capabilities (bounds, unavailable kinds like full_beard) instead of hard-coded ±10% sliders.
- [ ] Core: load_image should refuse/flag images produced by the simulator (`aesthetica.simulate.is_simulation()`), so simulations never get analysed as real photos.
- [ ] Consolidate REQUIREMENTS_*.txt into pyproject (done for dev/embeddings extras; matplotlib is dev-only).

## Final validation round (v3) — to run after the current fix passes land
- Fusion coverage on HELD-OUT mixed-quality sets (×1.2 factor was tuned on dev).
- Aesthetic score: interval widening / withholding on degraded copies (methodology fix), London same-person coverage.
- Attenuation flags present and respected (not_graded measures never graded or used for structure recommendations).
- recompute RPC: overrides change only dependent measurements; original result.json untouched.
- Single-photo measurement coverage under shared biases (fusion team saw 0.84–0.87 on some dev sets).
