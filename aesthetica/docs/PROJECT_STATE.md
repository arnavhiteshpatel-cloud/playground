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
| T1 Community intelligence | looksmaxxing methods, terminology, tiers | research/community, registry/terminology.yaml, registry/tier_frameworks.yaml, registry/community_measurements.yaml | running |
| T2 Scientific research | attractiveness literature, evidence grading | research/science | running |
| T4 Competitive intelligence | existing products | research/competitors | running |
| T6 Photography & optics (research) | perspective, pose, lighting, capture protocols | research/photography | running |
| T10 Improvement & encyclopedia | grooming/styling/photo evidence, recommendation registry | research/improvement, registry/recommendations.yaml | running |
| T15 Data, models, licensing | datasets, model licenses, provenance, privacy | research/datasets_models, registry/models.yaml, registry/datasets.yaml | running |
| T16a Validation harness (independent) | GT renders of CC-BY head scan, degradations, experiment suites, baselines | validation/ | running |
| T5/T6 Core engine | io, detect (+TTA), geometry (camera/pose/iris/frontalization), pipeline, CLI, JSON-RPC server | engine/aesthetica/{io,detect,geometry}, pipeline.py, cli.py, server.py | running |
| T7 Quality & segmentation | per-issue detection, per-region reliability, segmentation | engine/aesthetica/{quality,segment} | running |
| T3 Anatomy & measurement | anatomy research, landmark map, measurement registry, measure module | registry/measurements.yaml, registry/landmark_map.yaml, engine/aesthetica/measure, research/anatomy | running |
| T12/T13 App & UX | SwiftUI app, AestheticaCore, build/install scripts, macOS CI workflow | app/, scripts/, .github/workflows/macos.yml | running |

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
