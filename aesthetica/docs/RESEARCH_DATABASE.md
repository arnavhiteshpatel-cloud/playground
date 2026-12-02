# Research database: index of all research outputs and sources

This is the map of everything the project researched: what each body of work contains, where it lives, how many
sources it rests on, what kind of evidence they are, and whether it was independently reviewed and corrected. All
counts below were taken from the files on 2026-12-02. Use it to find the evidence behind any claim in the app.

**Evidence classes**, used in every research file, registry and report:
**1** directly measurable characteristic · **2** statistically supported attractiveness association ·
**3** subjective/variable preference · **4** community-specific (or professional) convention ·
**5** speculative, unsupported or contradicted.

**Verification rule (all teams).** A source is cited only if it was actually located. A number appears only if it
was seen in an abstract, a full text, a dataset file or a page that was fetched, or was computed in the project and
labelled "derived" or "computed here". `sources.json` records whether the full text was read
(`fulltext_read`) where a team tracked it.

---

## 1. Overview

| Area | Folder | Team | Main document(s) | Sources | Independent review |
|---|---|---|---|---|---|
| Attractiveness science | `research/science/` | T2 | `REPORT.md`, `evidence.yaml`, `feature_priors.yaml` | 146 | `research/reviews/review_science.md` (+ `citation_audit_science.csv`, 150 claims) |
| Community methods and vocabulary | `research/community/` | T1 | `REPORT.md`, `notes/` | 210 | `review_wave1.md` (+ `citation_audit_wave1.csv`) |
| Photography and optics | `research/photography/` | T6 | `ROBUSTNESS_SPEC_DRAFT.md` (Part 0 = the narrative review), `formulas.md`, `derivations/` | 82 | `review_wave1.md` |
| Improvement methods and encyclopedia | `research/improvement/` | T10 | `REPORT.md`, `encyclopedia/` (18 articles) | 148 | `review_wave1.md`; `recommendation_audit_v1.md` |
| Datasets, models, licensing, governance | `research/datasets_models/` | T15 | `REPORT.md`, `GOVERNANCE.md`, `scripts/` | 87 | `review_wave1.md` |
| Competitors | `research/competitors/` | T4 | `REPORT.md`, `feature_matrix.md` | 77 | `review_wave1.md` |
| Anatomy and measurement | `research/anatomy/` | T3 | `REPORT.md`, `measurement_sensitivity.md` | 59 | Evidence grades proposed by `review_science.md` (applied) |
| Aesthetic methodology | `research/methodology/` + `docs/METHODOLOGY.md` | T9 | scripts, `results/*.json`, `results/tables.md` | uses T2's sources | Rests on review_wave1 F-01–F-03 and review_science |
| Profile (lateral) analysis | `research/profile/` | Profile team | `README.md`, `results/`, `proposed_registry_entries.yaml` | 18 | — |
| Simulation | `research/simulation/` | T11 | `BENCHMARK.md`, `MODELS.md`, `results/bench.json`, `showcase/` | — | — |
| Encyclopedia (extra) | `research/encyclopedia_extra/` | Report & Knowledge | 13 articles | resolved via the knowledge base | — |
| Reviews and audits | `research/reviews/` | independent reviewers | see section 3 | — | — |
| Validation | `validation/` | T16 (independent) | `VALIDATION_PLAN.md`, `results/` | — | — |

In total the `research/*/sources.json` files hold 827 source records. Some appear in more than one area. The
knowledge base (`knowledge/sources.json`) indexes them, by plain id and by `area:id`, into 1,481 keys, of which
500 distinct sources are cited by its articles.

---

## 2. The research areas in detail

### 2.1 Attractiveness science (`research/science/`, Team 2)

* **REPORT.md**: an evidence review covering what a rating is (consensus vs private taste), averageness, symmetry,
  sexual dimorphism, adiposity and fWHR, skin, proportions (golden ratio, neoclassical canons), regional features,
  profile and dental aesthetics, expression, youthfulness, hair, holism, and computational prediction.
* **evidence.yaml**: 63 machine-readable findings. By class: (2) 37, (3) 11, (5) 9, (4) 4, (1) 2. By status:
  supported 44, unsupported 10, disputed 9. Each has effect sizes, study details and photo applicability.
* **feature_priors.yaml**: 19 feature families (direction, nonlinearity, sex dependence, score vs describe).
* **sources.json**: 146 sources (81 experiments, 43 cross-sectional studies, 9 meta-analyses, 7 reviews, 6
  systematic reviews). Full text read for 19; the rest at abstract level. `_notes.md` is the raw extraction log
  (excluded from the app). `_cache/` holds fetched abstracts (git-ignored).
* **Review (`research/reviews/review_science.md`)**: of 150 audited claims, 130 verified (86.7 %), 12 misquoted,
  6 not supported or contradicted by omitted evidence, 2 inaccessible. All 144 DOIs resolve. Corrections were
  applied to `research/science/`:
  * Foo 2017 coefficients were partial correlations reported as zero-order;
  * close-range photos *reduce* fWHR (the report had said "widen");
  * the "honest ceiling" depends on the face set and is not a universal constant;
  * "Tier-A" magnitudes come from rated or manipulated traits and are upper bounds for measured traits;
  * adiposity, canthal tilt and symmetry should be descriptive (findings F1, F6, F8 → decision D-015);
  * family redundancy (F10).

  The reviewer also proposed evidence grades for the 57 registry entries that were "to_be_reviewed"
  (`proposed_measurement_evidence_grades.yaml`). These have since been applied to `registry/measurements.yaml`.

### 2.2 Community methods and vocabulary (`research/community/`, Team 1)

* **REPORT.md**: there is no single "PSL scale"; tier order is stable but the numbers are not; population
  percentiles have no evidential basis; the most-used community metrics; academic tests of community claims.
* **Registries produced:** `registry/terminology.yaml` (109 terms: 49 display, 27 display only with a neutral
  alternative, 11 internal only, 22 do-not-use; slurs and racial hierarchy vocabulary are deliberately not listed
  beyond a single do-not-use note), `registry/tier_frameworks.yaml` (14 documented community frameworks),
  `registry/community_measurements.yaml` (34 community metrics with their claimed "ideals", quoted as written,
  ethnicity-specific ranges excluded).
* **sources.json**: 210 records (118 forum threads, 35 wiki pages, 25 Reddit pages, 18 papers, 13 blogs, 1 video).
  `notes/` holds extraction notes and an access log (excluded from the app). looksmax.org returned HTTP 403, so some
  threads were read from Common Crawl records.
* **Review (wave 1):** F-03 (critical): the tier bands originally came from a 2022 forum post that defines its scale
  for "only white males" → replaced by Aesthetica's own convention (D-012); offensive labels never shown. F-11:
  some community ideals were over-graded as class 2 → regraded.

### 2.3 Photography and optics (`research/photography/`, Team 6)

* **ROBUSTNESS_SPEC_DRAFT.md**: Part 0 is the condensed narrative review (perspective, smartphone realities,
  MediaPipe facts, iris scale, pose, expression, lighting, integrity, clinical protocols). Parts a–h: the issue
  catalogue I01–I33, corrections C01–C15 with enablement status, the uncertainty model, the measurement-sensitivity
  matrix, retake rules R01–R28, capture protocols, validation experiments V1–V10, open questions. Labels:
  `[S:id]` sourced, `[DERIVED]`, `[TBC]` (to be calibrated), `[TBV]` (to be validated).
* **formulas.md** and **derivations/** (`sensitivity_sim.py`, its output, and the MediaPipe canonical mesh with a
  NOTICE): all derived numbers.
* **sources.json**: 82 records (48 journal articles, 13 conference papers, 6 documentation pages, model cards,
  manufacturer specs, a standard).
* **Review (wave 1):** F-08 (capture gates disagree between teams), F-09 (iris scale: MediaPipe's iris implies
  ~13.2 mm HVID on London faces), F-10 (derived distortion numbers more precise than their assumptions), F-12 (the
  misquote "30 % wider than at 1.5 m" → corrected in 6 places: Ward 2018 compares with an *orthographic* view).
* How it is implemented: [PHOTOGRAPHIC_ROBUSTNESS.md](PHOTOGRAPHIC_ROBUSTNESS.md).

### 2.4 Improvement methods and encyclopedia (`research/improvement/`, Team 10)

* **REPORT.md**: evidence for photography, grooming, styling, skin care, makeup, glasses, facial hair, posture, and
  educational medical and dental topics; cost and language policies; harmful practices.
* **encyclopedia/**: 18 articles (photography, posture, expression, grooming, skin care, hair and face shape,
  hairline and hair loss, facial hair, eyebrows, glasses, makeup, clothing colour, dental aesthetics, orthodontics,
  dermatological and cosmetic/surgical procedures (educational), weight and health, harmful looksmaxxing
  practices).
* **Registries produced:** `registry/recommendations.yaml` (128 rules; evidence classes 1: 23, 2: 36, 3: 3, 4: 53,
  5: 13; categories everyday appearance 54, photo presentation 43, educational only 31) and
  `registry/observation_vocabulary.yaml` (120 observation keys).
* **sources.json**: 148 records (113 journal articles plus organisational, regulatory and cost pages).
* **Reviews:** wave 1 F-05 (triggers fired generically → extreme cutpoints, certainty requirement, goal opt-in),
  F-06 (demographic skew → person-relative keys only), F-07 (premature "reliable" labels), F-12 (misquote fixed).
  The engine team's **recommendation audit** (`research/reviews/recommendation_audit_v1.md`, development data only,
  232 items) found: guidance targeted the designed dominant factor first in 78 % of cases and in the top 3 in 96 %;
  0 factor-specific false positives on controls; 0 policy or safety violations; recommendations differ between
  inputs (mean pairwise Jaccard overlap 0.26 without answers).

### 2.5 Datasets, models, licensing and governance (`research/datasets_models/`, Team 15)

* **REPORT.md**: usable calibration datasets, excluded datasets (minors, no consent, access rules), rater
  variability computed from the files, model licences.
* **GOVERNANCE.md**: the data, model and privacy policy (local only, minimum data, provenance, storage, deletion,
  logging). See [PRIVACY.md §9](PRIVACY.md#9-policy-versus-implementation-honest-gaps) for what is implemented.
* **scripts/**: `london_verify.py`, `cfd_parse.py`, `cfd_ratio_corr.py`, `var_decomp.py`.
* **Registries produced:** `registry/datasets.yaml` (17 datasets plus a `heads` section) and `registry/models.yaml`
  (37 entries; see [MODELS.md](MODELS.md)).
* **sources.json**: 87 records (code, datasets, papers, models, documentation, licences).
* **Review (wave 1):** F-04 (commercial status undefined → personal, non-commercial scope, D-010), F-13 (model
  licence policy applied inconsistently; LaMa weights), F-14 (privacy and safety gaps: attestation, raw photos kept,
  exports, no age safeguard).

**Datasets** (registry `usable_for_project`; files in git-ignored `data/`, never redistributed):

| Dataset | Licence | Use in the project |
|---|---|---|
| Face Research Lab London Set (102 adults 18–54, 10 views each, 2,513 raters, 189-point templates) | CC BY 4.0, signed consent | Calibration and validation |
| 3DSK face set (100 adults 18–33, 200 raters per face sex, templates) | CC BY 4.0 as declared on OSF (vendor provenance caveat) | Calibration and validation |
| Chicago Face Database 3.0.1 norms (numbers only) | CFD terms: non-commercial scientific research, no redistribution | Validation only |
| SCUT-FBP5500, SCUT-FBP 500, MEBeauty, US Adult Faces 10k, LSAFBD, HotOrNot, LiveBeauty, Oslo, MPI, CelebA "attractive", One Million Impressions, FairFace | various | **Not used**: minors present or unknown, no consent or age labels, restrictive or missing licences (D-007) |
| Synthetic StyleGAN2 dev faces (`tpdne_*`) | MIT tag | Development smoke tests only |
| Head scans: Lee Perry-Smith (CC BY 3.0); Smithsonian life masks and busts (CC0) | as stated | Rendering synthetic validation images (`data/heads/HEADS_LICENSES.md`) |

### 2.6 Competitors (`research/competitors/`, Team 4)

* **REPORT.md** and **feature_matrix.md**: 44 products (mass-market AI rating apps, measurement-first tools,
  premium reports, clinical imaging, AR try-on). Findings: no consumer product shows calibrated measurement
  uncertainty; pose, perspective and lighting are unhandled in consumer 2D apps; most process photos in the cloud;
  dark monetisation patterns are common; accuracy claims are unvalidated. **Note:** an App Store app called
  "Aesthetica: AI Face Analysis" already exists. This only matters if the project were ever distributed (D-010).
* **sources.json**: 77 records (42 app-store pages, 25 official sites, 6 press, 3 reviews, 1 forum).
* The "launch" framing of this report is **not** a project goal (D-010).

### 2.7 Anatomy and measurement (`research/anatomy/`, Team 3)

* **REPORT.md**: the Farkas soft-tissue landmark → MediaPipe mapping with fidelity, what each view can measure, and
  what needs bone, 3D or clinical examination.
* **measurement_sensitivity.md** and **empirical/sensitivity_results.json**: measured drift of each measurement
  with yaw, pitch, roll, distance and lighting on development renders. Used by the registry, the uncertainty model
  and the guidance ranking.
* **norms/farkas2005_via_staka2017.csv**: published population norms used in the registry.
* **figures/**: landmark overlays (synthetic faces and renders only). **tools/**: overlay, sensitivity and
  registry-update scripts.
* **Registries produced:** `registry/measurements.yaml` (now 108 entries, including the profile team's 14
  additions) and `registry/landmark_map.yaml` (78 landmarks). See [MEASUREMENT_REGISTRY.md](MEASUREMENT_REGISTRY.md).
* **sources.json**: 59 records (36 cross-references to other teams' sources, 19 journal articles, 2 books; full text
  read for 4).

### 2.8 Aesthetic methodology (`research/methodology/`, Team 9)

* Scripts (all reproducible, listed in METHODOLOGY §10): feature extraction, embeddings, rater model, univariate
  checks, candidate evaluation, interactions, stability, photo jitter, fairness audit, individual agreement, final
  fit, tier evaluation, report tables; added after validation v2 and adversarial audit v1: `exposure_test.py`
  (exposure sweep), `degrade_calib.py` / `degrade_renorm.py` and `quality_fit.py` (input-quality term),
  `coverage_check.py` (same-person interval coverage) (METHODOLOGY §5.8).
* **results/**: `rater_model.json`, `univariate.json`, `candidates.json`, `interactions.json`, `stability.json`,
  `jitter.json`, `audit.json`, `individual_agreement.json`, `tier_eval.json`, `exposure_test.json`,
  `quality_calibration.json`, `coverage_check.json`, `tables.md`. These hold aggregate
  statistics only.
* Output: `registry/aesthetic_model_params.json` (fitted parameters) and the full write-up in
  [METHODOLOGY.md](METHODOLOGY.md). Headline: SigLIP ridge on the exposure-normalised crop, held-out r = 0.66; geometry-only r = 0.33–0.36;
  community-ideal scoring r = 0.19 (rejected).

### 2.9 Profile analysis (`research/profile/`)

`README.md` (method, integration, measured accuracy), `results/` (render and London evaluations, SD calibration),
`tools/`, `fixtures/` (one CC BY render with attribution), `figures/`, `proposed_registry_entries.yaml` (14 entries,
since merged into the registry), and `sources.json` (18 records, each with a verification note).

### 2.10 Simulation (`research/simulation/`, Team 11)

`BENCHMARK.md` (what ships, preservation tests: 0 changed pixels outside the edit mask in all 326 runs, the
limitations, and §13 on recognising re-encoded, resized, screenshotted or cropped simulations: 151/151 JPEG, resized
and screenshot-like copies refused, 0 false positives on 1,359 real photos), `MODELS.md` (provenance of optional models, and the proposed registry update for LaMa and SD 1.5),
`bench_simulate.py`, `summarize_bench.py`, `make_showcase.py`, `results/bench.json`, and `showcase/` (images made
only from synthetic faces and renders).

### 2.11 Encyclopedia extras (`research/encyclopedia_extra/`)

13 articles: how Aesthetica handles imperfect photos, privacy and local processing, reading your report,
looksmaxxing terminology and history, photography and perspective, limitations of photographic analysis, how
measurements work, methodological disagreements, rating scales and tier systems, common misconceptions, evidence
classes, attractiveness research overview, facial anatomy and landmarks.

---

## 3. Reviews and audits (`research/reviews/`)

| File | What | Key outcomes |
|---|---|---|
| `review_wave1.md` | Independent adversarial review of community, photography, improvement, datasets/models and competitor work | Citation audit: 197 DOIs resolve; 106 load-bearing citations checked (85 verified, 16 verified with caveat, 1 partly supported, 1 misquoted, fixed). Findings F-01–F-29 (4 critical, 14 major, 11 minor). 9 objective edits applied. Led to D-010, D-011, D-012; F-23 partly accepted in D-021 |
| `citation_audit_wave1.csv` | One row per audited citation | — |
| `review_science.md` | Independent review of the science evidence base | 150 claims: 86.7 % verified; corrections applied; proposed grades; led to D-015 |
| `citation_audit_science.csv` | One row per audited science claim | — |
| `proposed_measurement_evidence_grades.yaml` | Proposed evidence grades for 57 registry entries | Applied to `registry/measurements.yaml` |
| `recommendation_audit_v1.md` | Guidance and recommendation engine audit on development data | See 2.4 |
| `proposals_guidance_recommend.md` | Change requests from the guidance/recommendation team to other owners | For example, pass input summaries to `recommend.generate` explicitly |
| `adversarial_audit_v1.md` | Adversarial audit of the whole system: 71 adversarial stills, 9 videos, 8 multi-input sets, JSON-RPC fuzzing, privacy and network tracing | 27 findings (2 critical, 10 major, 15 minor). Critical: photos/video of different people fused and scored (B-01); MediaPipe usage logging to `play.googleapis.com` (A-11, mitigated during the audit, then enforced by D-019). 12 fixed during the audit with regression tests in `engine/tests/test_adversarial.py` |
| `adversarial_audit_v2.md` | Re-verification of every open v1 item and attacks on the new code (recompute, same-subject check, simulation fingerprints, export scrubbing, quality-driven withholding) | B-01–B-05 and B-07 verified fixed; 15 new findings: 8 fixed with tests, V2-09 (profiles merged without a same-person check) mitigated by a warning, V2-10 open at the time (fixed afterwards by re-calibrating the same-subject thresholds), V2-11–V2-15 minor and open. Engine suite 681 passed, 3 skipped |

## 4. Validation (`validation/`, Team 16, independent)

| Item | Content |
|---|---|
| `VALIDATION_PLAN.md` | Purpose, independence rules, dev/held-out splits, ground-truth sources, metrics, experiments, acceptance criteria, raw baseline, adversarial suite, ground-truth limits |
| `harness/` (+ `README.md`) | Renderer (three.js in headless Chromium), ground-truth landmark definition by back-projection, synthetic identities, degradations, dataset generation, evaluation |
| `experiments/*.yaml` | Experiment definitions (pose, distance/focal, lighting, degradations, scenarios, identities, `fresh_v2`, `fresh_v3`) |
| `scripts/` | Baseline, ground-truth definition, visibility cross-check, engine runs on held-out data and London, analysis and report; `v2_*` (component run, gain, iris scale, guidance and fusion, batch runner) and `v3_*` (jobs, same-subject pairs, guidance, attenuation and recompute, analysis, report) |
| `results/baseline_mediapipe.{md,json}` | Raw MediaPipe vs ground truth |
| `results/engine_validation_v1.{md,json}` | ENABLE / LIMIT / DISABLE verdicts (summary in [PHOTOGRAPHIC_ROBUSTNESS.md](PHOTOGRAPHIC_ROBUSTNESS.md)) |
| `results/render_selftest.json`, `evaluate_selftest.json`, `gt_definition_summary.json`, `visibility_crosscheck.json`, `identities_preview.jpg` | Harness self-checks |
| `results/engine_validation_v2.{md,json}` | Re-checks on the current engine plus a fresh held-out set, landmark "gain", mm scale, score consistency on London, guidance loop, fusion. Outcomes adopted as D-018. Headlines in [PHOTOGRAPHIC_ROBUSTNESS.md §10](PHOTOGRAPHIC_ROBUSTNESS.md#10-validation-status-and-known-failures) |
| `results/engine_validation_v3.{md,json}` | **Final round** (2026-12-02 08:37): fresh held-out views (`heldout_v3`) and London subjects outside every calibration. Final table: 11 ENABLE, 10 LIMIT, 2 DISABLE, plus the validators' "realistic confidence" statement. Summarised in [AUDIT.md §4](AUDIT.md#4-validation-v1--v3) |
| `results/plots/` | Degradation and pose plots of the harness |
| `out/`, `renders/` | Git-ignored raw outputs (real-face material stays here only) |

## 5. The built knowledge base (`knowledge/`)

Generated by `scripts/build_knowledge.py` (`--check` verifies it is up to date; it was up to date on 2026-12-02):
172 articles (108 generated measurement articles, 27 evidence-by-topic articles from `evidence.yaml`, 18 improvement
articles, 13 extra articles, 1 community-vocabulary glossary, and 5 user documents from `docs/`: user manual,
executive summary, methodology summary, privacy, photographic robustness), 22 categories, 500 cited sources, plus a
BM25 search index. Format: `knowledge/README.md` (its JSON example still shows older counts).

## 6. How to find the source of a claim

1. In the app or a report, every citation is an id such as `[rhodes2006]` or `science:rhodes2006`.
2. Look it up in `knowledge/sources.json` (keys are plain ids and `area:id`), or in the relevant
   `research/<area>/sources.json`.
3. For registry entries: `academic_sources`, `aesthetic_association_evidence.source_ids` and
   `reference_norms[].source_id` use the same ids. Community sources point to `research/community/sources.json` or
   to a registry entry (`registry/community_measurements.yaml#<id>`).
4. The build fails if an article cites an id that does not resolve, so ids in the knowledge base always resolve.
