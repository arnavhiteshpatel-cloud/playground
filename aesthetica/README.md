# Aesthetica

Aesthetica is a personal, offline facial-analysis app for Apple Silicon Macs (macOS 14 or later). You give it photos
or a short video of an adult face. On your Mac it then:

* places 478 facial landmarks and works out head pose, camera geometry and photo quality;
* computes up to 108 facial measurements (proportions, angles, asymmetry indices, profile angles), each with an
  uncertainty interval, a reliability label and an evidence class, or marks a measurement "not measurable" and
  says why;
* explains what is wrong with each photo for measurement purposes and how to retake it;
* estimates where a named reference rater panel would most likely place the face. This is shown as an interval and
  as probabilities for each tier, never as a bare number. The estimate is withheld when it cannot be made honestly;
* lists evidence-graded, optional suggestions (photography, grooming, styling, educational material);
* produces clearly labelled simulations (hair colour, glasses, facial hair, brows, educational geometry warps);
* exports PDF, HTML or JSON reports with privacy options;
* includes an offline encyclopedia of the research behind it.

Everything runs locally. The app starts a Python analysis engine as a child process and talks to it over
stdin/stdout. On macOS the engine runs in a deny-network sandbox, and its web traffic is also routed to a closed
local port, because one third-party library (MediaPipe) otherwise sends usage logs to Google (decision D-019,
[docs/PRIVACY.md](docs/PRIVACY.md)). The only network step is the one-time installer, which downloads Python
packages and verifies model files by SHA-256.

## What Aesthetica is not

* **Not medical or diagnostic.** No output is a health, clinical, weight or treatment assessment. Procedure articles
  are educational only and the app never recommends a procedure.
* **Not a judgement of worth.** The "score" estimates how *one specific group of mostly young online raters* rated
  *studio photos of about 100 young adults per sex*. It is not a property of the person, it does not predict any
  individual's opinion, and individual raters disagree with the panel average a great deal
  (see [docs/USER_MANUAL.md](docs/USER_MANUAL.md#7-what-the-numbers-mean-and-dont-mean)).
* **Not identity recognition.** It does no face recognition, re-identification or face search, and it stores no
  identity embeddings. The "same person?" check in multi-photo analysis compares an in-memory appearance embedding
  of each input only with the other inputs of the same analysis, never with anything else (decision D-020).
* **No sensitive inference.** Sex presentation is *chosen by you* and is never inferred from the image. Ethnicity,
  age, health and weight are never estimated, and skin tone is never an input to the score.
* **Not for minors or for analysing people without consent.** Each session asks you to confirm that the person
  is an adult (18+) who has consented. No automatic age estimation is used (decision D-014).

## Quick start

Full steps, requirements and troubleshooting: **[docs/INSTALL.md](docs/INSTALL.md)**.

```bash
# 1. get the project folder (the project lives in the aesthetica/ folder of this branch)
git clone --depth 1 --branch claude/determined-ritchie-z0eaa9 \
    https://github.com/arnavhiteshpatel-cloud/playground.git
cd playground/aesthetica

# 2. install the analysis engine (needs Python 3.10–3.12 or `uv`; downloads packages + ~393 MB of models once)
scripts/install_engine.sh --selftest

# 3. build the app (needs Xcode 16 or newer)
scripts/build_app.sh

# 4. launch
open dist/Aesthetica.app        # first launch of an ad-hoc-signed app: see INSTALL.md "Gatekeeper"
```

Then read **[docs/USER_MANUAL.md](docs/USER_MANUAL.md)**, especially "How to take good photos" and "What the numbers
mean and don't mean".

## Documentation

| Document | For |
|---|---|
| [docs/EXECUTIVE_SUMMARY.md](docs/EXECUTIVE_SUMMARY.md) | Two-page overview: what was built, what was validated, what is limited |
| [docs/INSTALL.md](docs/INSTALL.md) | Requirements, installation, updating, uninstalling, troubleshooting |
| [docs/USER_MANUAL.md](docs/USER_MANUAL.md) | Every feature, how to read the report, how to take good photos |
| [docs/PRIVACY.md](docs/PRIVACY.md) | What is stored where, what never leaves the Mac, deletion, exports |
| [docs/MAINTENANCE.md](docs/MAINTENANCE.md) | Architecture, tests, registries, re-fitting, validation, releasing, invariants |
| [docs/MODELS.md](docs/MODELS.md) | Every model file: source, licence, size, SHA-256, limits |
| [docs/PHOTOGRAPHIC_ROBUSTNESS.md](docs/PHOTOGRAPHIC_ROBUSTNESS.md) | How imperfect photos are detected, corrected (or not) and turned into uncertainty |
| [docs/MEASUREMENT_REGISTRY.md](docs/MEASUREMENT_REGISTRY.md) | How to read `registry/measurements.yaml`; table of all 108 measurements |
| [docs/RESEARCH_DATABASE.md](docs/RESEARCH_DATABASE.md) | Index of all research outputs, source databases and reviews |
| [docs/METHODOLOGY.md](docs/METHODOLOGY.md) | The scoring methodology and every number behind it |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Data contracts between app and engine |
| [docs/AUDIT.md](docs/AUDIT.md) | Independent audit: every review, validation and adversarial finding, what was fixed, what is open, realistic confidence per subsystem |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Decision log (D-001 … D-021) |
| [docs/TESTING_LOG.md](docs/TESTING_LOG.md) | CI and validation milestones |
| [docs/PERFORMANCE.md](docs/PERFORMANCE.md) | Timings and resource use |

`scripts/build_app.sh` also copies the `docs/*.md` files into the app bundle
(`Aesthetica.app/Contents/Resources/KnowledgeMarkdown/docs/`), so an offline copy is always on your Mac. The in-app
Encyclopedia (prebuilt knowledge base in `knowledge/`) includes the User Manual, this executive summary, the
methodology summary, the privacy page and the photographic-robustness page as articles
(see [USER_MANUAL.md §12](docs/USER_MANUAL.md#12-encyclopedia)).

## Repository map

```
aesthetica/
├── README.md                 this file
├── app/                      SwiftUI macOS app (Swift Package): AestheticaCore library + AestheticaApp executable
├── engine/                   Python analysis engine (package `aesthetica`, pyproject.toml, tests/)
│   └── aesthetica/           io, detect, geometry, segment, quality, measure, profile, fusion, video,
│                             reconstruct, aesthetics, guidance, recommend, report, simulate, pipeline/cli/server
├── registry/                 methodology data kept outside the code (measurements, landmarks, models, datasets,
│                             recommendations, observation vocabulary/mapping, terminology, tier frameworks,
│                             aesthetic model policy + fitted parameters)
├── research/                 research outputs per team (reports, sources.json, scripts, reviews)
├── knowledge/                generated offline knowledge base (index.json, search_index.json, sources.json)
├── validation/               independent validation harness, experiments, results
├── scripts/                  install_engine.sh, build_app.sh, build_knowledge.py
├── docs/                     documentation
├── .github/workflows/        macOS CI (build, tests, app artefact)
├── models/                   model files (git-ignored; downloaded by the installer)
└── data/                     datasets and derived caches (git-ignored; local only, never published)
```

## Status (2026-12-02)

* **Feature-complete for its personal scope.** Engine 0.1.0, methodology `aesthetica-methodology-0.1.0`, result
  schema 1.0. JSON-RPC methods: `ping`, `analyze`, `cancel`, `quick_check`, `photo_lab`, `simulate`, `export`,
  `recompute` (manual landmark correction) and `shutdown`.
* **Tests.** The engine suite collects 688 tests; on the final code they pass on Linux with the same MediaPipe,
  ONNX Runtime and OpenCV versions the Mac installer fetches. The final Swift code, all targets including the SwiftUI
  app, compiles on macOS and its 137 core tests pass (run 46864372060, Intel macOS image). On Apple Silicon, the last
  engine run (46831115085) passed pytest (622 tests then), the self-test, a real analysis and a landmark recompute
  **inside the app's deny-network sandbox**, and the Swift↔engine integration tests; the app bundle was last built
  and codesign-verified there in run 46818144974. GitHub's Apple Silicon runners were saturated for the last ~3 hours
  of the work, so the final commits have not run on Apple Silicon (`docs/TESTING_LOG.md`).
* **Independent validation is final** (v3, `validation/results/engine_validation_v3.md`): 11 functions ENABLED,
  10 LIMITED, 2 DISABLED (absolute millimetre values, and grading of measurements the landmark model strongly
  compresses). Two adversarial audits and three research reviews are consolidated, with what was fixed and what is
  open, in **[docs/AUDIT.md](docs/AUDIT.md)**.
* **What is validated:** geometry and its uncertainty on synthetic renders with exact ground truth, and correct
  refusal behaviour. **Partly validated:** landmark accuracy on real faces (no metric ground truth). **Not validated
  externally:** the overall estimate on real phone photos; its accuracy rests on held-out tests on the two rater
  panels themselves (r = 0.66 with the panel average).
* **Not yet used by a person on a Mac.** The SwiftUI app compiles and its engine connection is tested on GitHub's
  macOS machines, but its screens, the camera, Vision and SceneKit have not been exercised interactively
  (`app/BUILD_STATUS.md`). The pitch sign of the capture assistant is unverified; Capture has an "Invert up/down
  guidance" switch for this.
* Open items: [docs/AUDIT.md §5.3 and §6.2](docs/AUDIT.md#53-still-open) and
  [docs/MAINTENANCE.md](docs/MAINTENANCE.md#12-known-limitations-and-open-items).

## Scope and licensing

**Personal, non-commercial use (decision D-010).** Aesthetica is a personal tool for its owner and consenting
adults. The licence and consent conclusions behind it (reference datasets used locally under CC BY, optional
models with research-oriented terms, the consent scope of the rated photo sets) were reached *for that scope
only*. Any distribution or monetisation needs a fresh licence and consent review first. No licence file has been
added for Aesthetica's own code.

**Third-party models** (details, versions and SHA-256 in [docs/MODELS.md](docs/MODELS.md)):

* MediaPipe Face Landmarker, BlazeFace short-range detector, Selfie Multiclass segmenter, Hair segmenter (Google)
  are under Apache-2.0. The MediaPipe canonical face mesh (`canonical_face_model.obj`), embedded in the engine for
  topology and symmetry, is also Apache-2.0.
* SigLIP base patch16-224 vision tower (Google, Apache-2.0), used as the ONNX export by Xenova on Hugging Face. It
  runs with onnxruntime (MIT).
* *Optional, not installed by the installer:* LaMa inpainting (`lama_fp32.onnx`, Carve/LaMa-ONNX re-host of
  advimman/lama). The code is Apache-2.0, but the weights were trained on Places2, whose terms are
  research-oriented. It is used only for one experimental, default-off simulation.

**Validation and reference data** (used only on the developer's machine, never redistributed, never in the app
bundle, git-ignored):

* Face Research Lab London Set, CC BY 4.0. *DeBruine, L. M. & Jones, B. C. (2017) Face Research Lab London Set.
  figshare. doi:10.6084/m9.figshare.5047666.*
* 3DSK face set with WebMorph templates, CC BY 4.0 as declared on OSF (DOI 10.17605/OSF.IO/A3947, DeBruine &
  Jones). The original photo vendor's terms could not be verified, so it is kept local.
* Chicago Face Database 3.0.1 norms (numbers only, no images), used under the CFD terms of use: non-commercial
  scientific research only, no redistribution.
* Head scan "Infinite, 3D Head Scan by Lee Perry-Smith" (Infinite-Realities), CC BY 3.0, as redistributed in the
  three.js examples. It is used to render synthetic validation images.
* three.js r170 (MIT), vendored in `validation/harness/web/`.
* Synthetic StyleGAN2 development faces (thispersondoesnotexist via a Hugging Face dataset tagged MIT; see
  `data/dev_faces/SOURCES.md`). One synthetic face is embedded in `engine/aesthetica/detect/_selftest_image.py` for
  the self-test.

Only aggregate statistics and fitted parameters derived from the rated datasets are committed, in
`registry/aesthetic_model_params.json` and `research/methodology/results/`. Python dependencies are installed from
PyPI under their own licences; see `engine/pyproject.toml`.
