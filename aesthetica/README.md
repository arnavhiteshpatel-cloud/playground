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
stdin/stdout. Neither the app nor the engine contains code that opens a network connection during analysis. The only
network step is the one-time installer, which downloads Python packages and verifies model files by SHA-256.

## What Aesthetica is not

* **Not medical or diagnostic.** No output is a health, clinical, weight or treatment assessment. Procedure articles
  are educational only and the app never recommends a procedure.
* **Not a judgement of worth.** The "score" estimates how *one specific group of mostly young online raters* rated
  *studio photos of about 100 young adults per sex*. It is not a property of the person, it does not predict any
  individual's opinion, and individual raters disagree with the panel average a great deal
  (see [docs/USER_MANUAL.md](docs/USER_MANUAL.md#what-the-numbers-mean-and-dont-mean)).
* **Not identity recognition.** It does no face recognition, re-identification or face search, and it does not use
  or store identity embeddings. The "same person?" check in multi-photo analysis compares measurements only and
  says so.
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
| [docs/DECISIONS.md](docs/DECISIONS.md) | Decision log (D-001 …) |

`scripts/build_app.sh` also copies the `docs/*.md` files into the app bundle
(`Aesthetica.app/Contents/Resources/Knowledge/docs/`), so an offline copy is always on your Mac. The in-app
Encyclopedia shows the prebuilt knowledge base (`knowledge/`), which does not currently include these documents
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

* Engine 0.1.0, methodology `aesthetica-methodology-0.1.0`, result schema 1.0. The engine test suite has 460 tests
  (`pytest --collect-only`). The engine self-test passes on the development container. The last recorded macOS CI
  run (TESTING_LOG) built the app and passed the Swift↔engine integration tests.
* The SwiftUI app has been **compiled** on GitHub's macOS runners, but its interactive behaviour (UI, camera,
  Vision, SceneKit) had not been exercised on a real Mac when this was written (`app/BUILD_STATUS.md`). The pitch
  sign of the capture assistant is unverified; Capture has an "Invert up/down guidance" switch for this.
* Some engine corrections are switched on only where independent validation showed that they reduce error, and
  are limited or disabled elsewhere (`validation/results/engine_validation_v1.md`; summary in
  [docs/PHOTOGRAPHIC_ROBUSTNESS.md](docs/PHOTOGRAPHIC_ROBUSTNESS.md)). A second validation round (v2, with fresh
  held-out data) published a first report on 2026-12-02 (`validation/results/engine_validation_v2.md`).
  TODO(final numbers): update this line when v2 is final.
* Known gaps are listed in [docs/MAINTENANCE.md](docs/MAINTENANCE.md#12-known-limitations-and-open-items) (for
  example: manual landmark correction is saved but cannot yet be recomputed by the engine, and absolute millimetre
  measurements are withheld).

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
