# Independent audit: consolidated findings

This document brings together every independent check made on Aesthetica up to 2026-12-02. It says what each
check found, what was fixed (with the evidence), what is still open, and how far each part of the system can
realistically be trusted. It summarises; the source documents hold the detail and are listed in section 1.

"Independent" means the reviewers, validators and auditors did not build the code or research they checked. The
validation team tested on held-out data the engine teams were not allowed to tune on (VALIDATION_PLAN §0). The
adversarial auditors ran the engine end to end and reviewed the Swift code without running it, because no Mac was
available. The documentation team (author of this file) compared every user-facing document with the code.

---

## 1. Sources

| Check | Document | What was examined |
|---|---|---|
| Research review, wave 1 | `research/reviews/review_wave1.md`, `citation_audit_wave1.csv` | Community, photography, improvement, datasets/models and competitor research and their registries: 197 DOIs resolved, 106 load-bearing citations checked, findings F-01–F-29 |
| Science review | `research/reviews/review_science.md`, `citation_audit_science.csv`, `proposed_measurement_evidence_grades.yaml` | The attractiveness-science evidence base: 150 claims audited, findings F1–F22, evidence grades for 57 registry entries |
| Recommendation audit | `research/reviews/recommendation_audit_v1.md` | Guidance and recommendation behaviour on 232 development items and 101 London faces |
| Validation v1 | `validation/results/engine_validation_v1.md` | Engine on the held-out synthetic split (865 items) plus 102 real London faces |
| Validation v2 | `validation/results/engine_validation_v2.md` | Re-check on the current engine with a fresh held-out set; landmark "gain"; mm scale; score consistency; guidance loop; fusion |
| Validation v3 (final) | `validation/results/engine_validation_v3.md` | Final ENABLE/LIMIT/DISABLE table on fresh held-out views (`heldout_v3`) and London subjects outside every calibration, plus the validators' "realistic confidence" statement |
| Adversarial audit v1 | `research/reviews/adversarial_audit_v1.md` | 71 adversarial stills, 9 videos, 8 multi-input sets, JSON-RPC fuzzing, privacy and network tracing (strace) |
| Adversarial audit v2 | `research/reviews/adversarial_audit_v2.md` | Re-verification of every v1 item still open, and attacks on new code (recompute, same-subject check, simulation fingerprints, export scrubbing, quality-driven withholding) |
| Docs-vs-code check | this file, section 6 | Every claim in README, INSTALL, USER_MANUAL, PRIVACY, MAINTENANCE, MODELS, PHOTOGRAPHIC_ROBUSTNESS, MEASUREMENT_REGISTRY and RESEARCH_DATABASE compared with the code on 2026-12-02 |

Test state at the end of the work: `pytest` collects 688 engine tests (2026-12-02); on the final code, on Linux with
the same MediaPipe/ONNX Runtime/OpenCV versions as the Mac install, **685 passed, 3 skipped, 0 failed**. The final
Swift code (all targets, including the SwiftUI app) compiles on macOS and its 137 core tests pass (run 46864372060,
Intel macOS image; that job found and the work fixed a real bug in video location stripping). The last Apple Silicon
engine job (run 46831115085) passed 622 tests, the self-test, a real analysis and a recompute **under the app's
deny-network sandbox**, and the Swift integration test `testEngineRunsWithNetworkDenied`; the bundle was last
assembled and codesign-verified on Apple Silicon in run 46818144974. Thirteen later Apple Silicon attempts were
cancelled unstarted for lack of hosted runners (`docs/TESTING_LOG.md`). The app's interactive UI has still never been run on a Mac (`app/BUILD_STATUS.md`).

## 2. Summary

| Source | Found | Fixed or adopted | Mitigated / accepted by decision | Still open |
|---|---|---|---|---|
| Wave 1 review | 29 (4 critical, 14 major, 11 minor) | 9 objective edits applied by the reviewer; the critical items were resolved by decisions D-010, D-011, D-012 and redesigns | F-17 (score shown by default) overridden by an explicit user requirement (D-011); F-23 partly accepted (D-021) | F-14b (originals kept), F-15/F-16 (consent/provenance only acceptable under the personal scope D-010) |
| Science review | 22 (1 critical, 11 major, 10 minor) | 28 corrections applied to `research/science/`; F1 → D-015; evidence grades applied to the registry | — | Judgement items left as recommendations (e.g. F13, F20) |
| Validation v1 → v3 | v3 table: 11 ENABLE, 10 LIMIT, 2 DISABLE | Every v1 failure has an engine change (section 4) | — | The 10 LIMIT items (section 4.3) |
| Adversarial v1 | 27 (2 critical, 10 major, 15 minor) | 12 fixed during v1 (A-01–A-10, A-12, A-13), plus B-01, B-02, B-03, B-04, B-05, B-07 fixed and verified in v2 | A-11 network egress mitigated and then enforced (D-019); B-08 accepted by D-021 | B-06, B-09–B-14 (minor) |
| Adversarial v2 | 15 new (1 critical, 6 major, 8 minor) | 8 fixed with regression tests in the audit; V2-10 fixed afterwards by the fusion team | V2-09 (profiles merged without a same-person check) mitigated by an explicit warning | V2-11–V2-15 (minor) |
| Docs vs code | 10 discrepancies in the first draft | All 10 verified fixed in code (section 6) | — | Remaining drift listed in section 6.2 |

---

## 3. Research reviews

### 3.1 Wave 1 (community, photography, improvement, datasets/models, competitors)

**Critical findings and what happened**

| ID | Finding | Resolution | Evidence |
|---|---|---|---|
| F-01 | The proposed tier display ("indeterminate — retake photos" whenever uncertain) would have shown "indeterminate" for ~83 % of users even at r = 0.8, and blamed the photos | Most likely tier + probability + plausible range; tier probabilities always shown; "retake photos" only when photo/measurement variance dominates (D-011) | `registry/aesthetic_model.yaml → tiers.rules`; `aesthetics/assess.py` |
| F-02 | ~100 faces per sex cannot support fine percentiles; two unlinked panels | Percentiles reported per named panel, capped to 2–98 %; display capped to 3.0–7.0; panels linked only by within-panel z | METHODOLOGY §1.2, §7.6 |
| F-03 | Tier band edges came from a forum post defined for "only white males" | Aesthetica's own integer-rounding bands (D-012); offensive labels never shown | `aesthetic_model.yaml → tiers` |
| F-04 | Commercial vs personal status undefined, although licence and consent conclusions depended on it | Personal, non-commercial scope (D-010); distribution needs a new audit | `docs/DECISIONS.md` |

**Major findings:** F-05/F-06/F-07/F-08 (generic or demographically skewed recommendation triggers, premature
"reliable" labels, conflicting capture gates) were addressed in `registry/observation_mapping.yaml`: extreme
10th/90th-percentile cut-points with P ≥ 0.975 after uncertainty, person-relative-only contrast and eyelid keys, caps
by detector class, perspective bias propagated as an interval. The recommendation audit then measured 0 policy
violations, and the structure-based rules fired for at most 7.9 % of the 101 London faces. F-09 (iris scale) →
÷ 1.06 correction and D-013 (mm withheld). F-12 (Ward 2018 misquote) was fixed in 6 places. F-13 (LaMa
licence/provenance) → the registry entry is now optional, not recommended, with no download (section 6). F-14
(privacy gaps) → per-session attestation, export defaults off, GPS removed from library copies, backup exclusion;
"don't keep originals" was **not** adopted. F-17 (score visible by default) was overridden by an explicit user
requirement (D-011). F-18 (contribution breakdown) → components are shown, but only evidence-supported families
are named.

**Minor:** F-19, F-21, F-22, F-24–F-29 were partly fixed by the reviewer's edit log (E1–E9). F-23 (Chad/Stacy/Becky
flagged `offensive: false`) was partly accepted: community terms stay available as secondary, marked labels that
can be hidden, because the user explicitly asked for community terminology (D-021).

### 3.2 Science review

* **F1 (critical):** adiposity was a scored family with a female "optimum" straddling the underweight cut-off →
  **D-015**: adiposity, symmetry and canthal tilt are descriptive only; literature effect sizes are never used as
  weights. Verified by the adversarial audit: "no adiposity term in any shipped model".
* **Corrections applied** (28 edits in `research/science/`): Foo 2017 partial vs zero-order correlations; the
  direction of close-range distortion (fWHR is *smaller* close up); the "honest ceiling" depends on the face set;
  a SCUT-FBP table misread; metadata errors.
* **Grades:** the 57 ungraded registry entries received proposed evidence grades, which have since been applied
  (`registry/measurements.yaml` has no `to_be_reviewed` entry left).
* **Design consequences adopted:** weights fitted on rated data with held-out validation (METHODOLOGY §6); a
  family redundancy map so that no proxy is scored next to its family (F10); the individual-rater band is
  estimated from the panels' own rating matrices rather than quoted (F4).

---

## 4. Validation v1 → v3

### 4.1 What v1 found and how each failure was answered

| v1 failure | Engine change | Final status (v3) |
|---|---|---|
| Iris gate passed 21 closed-eye renders; MediaPipe iris 6.2 % larger than manual | Stricter two-eye gate; iris ÷ 1.06 | Closed-eye iris use 0 (v2 and v3). mm values remain **DISABLED**: individual scale error ~5.5 % SD (v2 §2) |
| Profiles detected as frontal (82 of 189 London profile detections) | Lateral-view check + plausibility gate; separate silhouette-based profile module | ENABLE: 0/103 (v2) and 0/9 (v3) profiles gave frontal-landmark measurements |
| Yaw under-estimated beyond 40° with over-confident SD | SD inflation by view band; yaw flagged as a lower bound; frontal measures excluded from 35° | LIMIT: 37/43 excluded at a true 35–53°; roll SD coverage 0.72 there |
| Distance biased (+9.3 % with EXIF, −38.5 % without) | Face-size prior 0.948; numeric distance only with trusted EXIF | ENABLE: median 0.7 %, coverage 1.00 with EXIF; no number without EXIF |
| Stale-EXIF crops not detected (0/5) | Stale-EXIF rules | ENABLE: 5/5 flagged, bounds cover 5/5 |
| TTA landmark SD ~3.6× too small | Per-region inflation (v1) + residual factors (v2) | ENABLE: 2-SD coverage 0.975 on fresh data |
| Normalisation without EXIF over-corrects widths | Disabled without trusted EXIF; per-measurement policy | Registry: 14 enable, 9 limit, 85 disable |

### 4.2 What v2 added

Landmark "gain": MediaPipe pulls faces toward its average shape, so real differences between people are
under-reported (nose width ~0.2–0.3 of the true change, jaw ~0.4). Policy (D-018): 11 registry measurements are
flagged `not_graded` (never compared with norms, never used for strengths, weaknesses or recommendations) and 12
are `widen` (interpretation interval widened by 1/gain). Implemented in `aesthetica.measure.annotate_attenuation`
and verified in v3 §3 (no missing flags; none used for strengths, weaker points, components or recommendations).
v2 also triggered exposure normalisation of the appearance model and a calibrated input-quality term
(METHODOLOGY §5.8), and the rule that measured corrections outrank generic "add a view" guidance.

### 4.3 Final verdicts (v3, 2026-12-02 08:37)

**ENABLE (11):** fusion of mixed photo pools (coverage 0.944; fused error 1.50 vs 1.78 for the median single photo);
score under degraded copies (always inside the original interval; width ratio 1.00–1.08); score neutral vs smiling
(median difference 0.20, inside the interval 100 %, same tier 71 %); withholding on ¾ views (100 %); not-graded
measures kept out of grading; manual-landmark `recompute` (only dependent measurements change, `result.json`
untouched, revert reproduces); numeric distance only with trusted EXIF; calibrated landmark SD; profile routing;
retake guidance (targeted the introduced error 15/15, error fell every time, no generic first item); stale-EXIF
detection.

**LIMIT (10):**
1. Fusion when every photo shares the same close-range bias: coverage 0.855.
2. Single-photo intervals under that shared bias (26 mm, 0.28–0.34 m, no EXIF): coverage 0.866.
3. A strong blue colour cast is always withheld, a warm cast never; the cool-cast threshold needs checking on real
   indoor photos.
4. Not-graded measures leaked into region observations. **Fixed after v3**: `describe_regions` now skips
   `not_graded` ids (`aesthetics/assess.py`), with a regression test per TESTING_LOG.
5. Same-subject check: it rarely decides across poses (front vs ¾ confirmed in only ~45 %; up to 22.5 % of
   different-person front/¾ pairs left "unconfirmed").
6. Same-subject check inside fusion: 1/15 single-identity sets had an input excluded as "a different person"; the
   message quotes the highest similarity, which reads as contradictory (still the case in
   `fusion/identity.py`).
7. Pose SD coverage < 0.90 for yaw at 30–35° (0.86), pitch at 35–53° (0.86), roll at 35–53° (0.72).
8. Frontal exclusion at 35–53°: 37/43; 1/136 wrongly excluded below 30°.
9. Guidance ranking: a hard side shadow was reported first as an occluding "object" in 3/15 loops.
10. Reliability labels after following guidance: the count of high/moderate measurements fell when moving from
    0.30 m to 1.5 m with a 2× lens, although the error fell.

**DISABLE (2):** absolute mm measurements (D-013 stays); interpreting strongly attenuated measures (`not_graded`).

---

## 5. Adversarial audits

### 5.1 Fixed (with regression tests in `engine/tests/test_adversarial.py`, 51 tests)

| ID | Problem | Fix |
|---|---|---|
| B-01 (critical) | Photos or video of **different people** were fused and scored | Same-subject check on the in-memory appearance embedding among the analysis's own inputs (D-020): majority grouping, separate analyses with no score when there is no majority, video identity tracking; plus V2-01 (unconfirmed pairs cannot form a majority) and V2-08 (one vote per source) |
| A-11 (critical) | MediaPipe's native library sent usage logs to `play.googleapis.com` at every model load | `aesthetica/offline.py` routes all proxy-aware egress to a closed port; on macOS the app launches the engine under `sandbox-exec (deny network*)` and shows "network access denied" only after a probe confirms it (D-019). Verified with strace on Linux and in macOS CI |
| B-02 | Score moved with photo processing (darkening raised it) while the interval stayed fixed | Exposure-normalised embedding, calibrated input-quality term, withholding on heavy degradation (METHODOLOGY §5.8). v2: very dark photo 4.7 vs 4.8 clean (was 5.5 vs 4.1) |
| B-03 | A simulation saved as JPEG was analysed as a real photo | Visible-badge detection + perceptual-hash registry (`simulate/fingerprint.py`): JPEG, resized and screenshot copies 151/151 refused; 0 false positives on 1,359 real photos |
| B-04 | Upside-down frontal photo produced fabricated "profile" measurements | Profile plausibility gate requires positive evidence of an upright lateral head: 165/165 negatives refused (in-sample) |
| B-05, A-13, V2-07 | Deleting an analysis while the engine was writing re-created the folder | App cancels and waits for the engine before deleting; the engine refuses to re-create deleted analysis folders (analysis, simulate, export) |
| B-07, V2-02–V2-04 | No `recompute`; then hostile overrides | `measure.recompute` with plausibility checks (eye spacing, left/right order, vertical order, displacement), limits on input size, refusal for excluded inputs |
| A-06, A-07, V2-05 | Score given with hidden eyes, two similar faces, or a two-person video | Withheld: eyes region unusable, another face ≥ 70 % of the area, ambiguous video subject |
| V2-10 | Same-subject thresholds were calibrated on plain SigLIP embeddings while the pipeline compared the exposure-normalised (`expnorm_v1`) ones (4.9 % of same-person frontal pairs judged "different") | Thresholds and cohort mean re-calibrated on exactly the embedding the pipeline compares; `fusion/identity_calibration.json` records the embedding pipeline (id `5f26e76ff3dbd167`), and a test plus a result note catch any mismatch (`test_identity_calibration_matches_embedding_pipeline_in_use`). New in-sample rates: frontal–frontal 2.0 % same judged different, 1.0 % different judged same (`fusion/README.md`). Not re-validated independently: v3 (08:37) ran before this change |
| A-01–A-05, A-08–A-10, A-12, V2-04, V2-06 | JSON-RPC crashes on deep nesting / bad UTF-8 / odd ids; path traversal in simulate/export; option validation; memory blow-up on large RGBA PNGs; face boxes and manual landmarks surviving a "no landmarks" export | Each fixed with a test |

### 5.2 Accepted by decision

* **B-08 / wave-1 F-23:** community tier terms ("LTN / LTB", "Chadlite / Stacylite") stay available as secondary,
  marked labels that can be switched off (Settings → "Show community tier terms"). Terms flagged offensive or
  do-not-use are never shown (D-021). `registry/terminology.yaml` still marks Chad/Stacy/Becky `offensive: false`.

### 5.3 Still open

| ID | Severity | Issue |
|---|---|---|
| V2-09 | critical, mitigated | A side-profile photo of another person can be merged; profiles are never compared by the same-subject check. Mitigation: an explicit limitation on every merged profile in a multi-input analysis, plus `inputs[].identity_check = "not_possible_profile_view"` |
| V2-11 | minor | Real photos with a dark corner caption resembling the SIMULATION badge can be refused |
| V2-12 | minor | A crop that removes the badge defeats detection for subtle simulations (hair colour, brows, makeup, warps) |
| V2-13 | minor | The simulation hash registry is trusted from up to 3 parent folders of a photo (poisonable with local write access) |
| V2-14 | minor | Simulation check costs 0.4–2 s per input |
| V2-15 | minor | Geometric edits (a 1.37× stretch) are not flagged; warp detection is not implemented |
| B-06 | minor | A cartoon is reported with a "lateral/profile" reason instead of "not a photographic face" (no score is given) |
| B-09 | minor | Mesh files and `reconstruction` use "mm" from the unvalidated iris prior |
| B-10 | minor | The app-side fallback JSON export filter is weaker than the engine's (used only when the engine lacks `export`) |
| B-11 | minor | Original photos are kept in the library by default (GPS is now removed) |
| B-12 | minor | Two precisions of the score shown together in the app |
| B-13 | minor | Very large photos (> ~50 MP) can exhaust memory on a loaded machine |
| B-14 | minor | Limitations and stderr can contain absolute paths (local only; exports scrub them) |

---

## 6. Documentation vs code

### 6.1 Discrepancies reported in the first documentation draft, re-verified against the code

| # | Discrepancy (first draft) | Status | Evidence |
|---|---|---|---|
| 1 | The app's "photos and landmarks off" did not remove landmark coordinates from engine JSON exports | **Fixed** | `ExportPrivacy` sends all four engine keys explicitly, all defaulting to off (`app/Sources/AestheticaCore/Engine/EngineAPI.swift`); the engine also scrubs `geometry`, `bbox`, manual landmarks (`report/privacy.py`) |
| 2 | Analyze screen said "Unspecified uses pooled reference ranges" | **Fixed** | `AnalyzeView.swift` and `SettingsView.swift` now say score and reference positions are withheld; the report offers "View with Female/Male Reference" |
| 3 | Only budget/maintenance reached the recommendation engine | **Fixed** | `UserPreferences` catalogue + Preferences sheet sent as `user_prefs` (`EngineAPI.swift`, `PreferencesView.swift`) |
| 4 | App default TTA 4 vs validated 8 | **Fixed** | `PerformanceMode.standard` = 8 passes (default), `.faster` = 4 |
| 5 | Capture: 6.5–7 s head-turn video; ¾ at 35° inside the exclusion band | **Fixed** | 15 s recording; ¾ targets 30° ± 4°, profiles 85° ± 5° (`CaptureGuidance.swift`, `CaptureView.swift`) |
| 6 | Library copies kept GPS; no backup exclusion | **Fixed** | Lossless copy with `kCGImageMetadataShouldExcludeGPS` (`ImageLoader.swift`), warning if impossible; Time Machine exclusion on by default (`LibraryStore.setExcludedFromBackup`) |
| 7 | Result provenance listed only the face landmarker | **Fixed** | `pipeline.provenance()` also lists SigLIP and both segmenters (confirmed in a fresh analysis) |
| 8 | `paths.py` pointed to a non-existent `scripts/fetch_models.py` | **Fixed** | Message now names `scripts/install_engine.sh` |
| 9 | `lama_big` registry entry said "PERMISSIVE … recommended" | **Fixed** | `recommended: false`, `required: false`, notes state optional download and research-oriented weight terms |
| 10 | v2 attenuation flags not implemented | **Fixed** | `measure.annotate_attenuation`; 23 attenuated flags in a fresh analysis (11 `not_graded` + 12 `widen` registry ids) |

Also verified: manual landmark correction works end to end (engine `recompute` → `result_manual.json`, app
Original/Corrected switch); the Encyclopedia reads the prebuilt knowledge base, which now includes the User Manual,
the executive summary, the methodology summary, the privacy page and the photographic-robustness page
(`DOC_ARTICLES` in `scripts/build_knowledge.py`, tested in `engine/tests/test_report_knowledge.py`).

Fixed in the documentation during this pass: the app-bundle path of the copied documents is
`Resources/KnowledgeMarkdown/docs/` (README and manual said `Resources/Knowledge/docs/`); every `TODO(final …)`
marker except the performance figures (owned by `docs/PERFORMANCE.md`) is resolved.

### 6.2 Remaining drift found in the final consistency pass (files owned by other teams)

* `docs/METHODOLOGY.md` §7.5 says that "in every withheld case" the output still contains descriptive positions
  (`regions`). With "unspecified" the code returns none (`aesthetics/assess.py`: `regions = … if sex in ("female",
  "male") else []`), and when inputs show different people no assessment content is produced. (§1.3 was corrected.)
* `docs/METHODOLOGY.md` §7.1 lists the scoreable expressions as {neutral, smile_closed, smile};
  `registry/aesthetic_model.yaml → withholding.expressions_scored`, which the code follows, accepts every state
  except `eyes_closed`.
* `docs/METHODOLOGY.md` §5.1 gives the appearance-mode photo-domain SD as 0.79; §7.4 and the shipped parameters use
  0.57 (the value after exposure normalisation).
* `app/README.md` still lists "`report/privacy.py` should drop `measurements[].geometry`" as a request (the engine
  already does), and its Encyclopedia bullet describes Markdown from `Resources/Knowledge` (the app prefers the
  prebuilt knowledge base; the bundled Markdown is in `Resources/KnowledgeMarkdown`).
* `engine/aesthetica/fusion/README.md` "known weaknesses" still quotes the pre-V2-10 pairwise rates (FAR 5–7 %
  frontal, ~24 % frontal-vs-¾); its own calibration table gives the current ones.
* `docs/PROJECT_STATE.md` "Integration TODO" is partly stale (profile routing, simulated-image refusal, Style Lab
  capabilities, landmark gain, validation re-runs and knowledge-base rebuild are done).
* `docs/ARCHITECTURE.md` §4 names `docs/schemas/analysis_result.md`, which does not exist.
* `registry/terminology.yaml` keeps `offensive: false` for the Chad, Stacy and Becky entries, although the Chad
  entry's own note links the term to incel violence rhetoric (display as a secondary label accepted by D-021).
* Code inconsistency, not drift: Capture's standard sequence aims ¾ views at 30°
  (`app/Sources/AestheticaCore/Capture/CaptureGuidance.swift`), the engine's personalised capture plan at 45°
  (`engine/aesthetica/guidance/plan.py`). Both are documented in the manual.

---

## 7. Realistic confidence by subsystem

"Validated" means measured on data the builders did not tune on. Synthetic evidence comes from one head scan
family (closed eyes, neutral, one texture); real-face evidence comes from studio photos of young adults, without
metric ground truth.

| Subsystem | Confidence | Basis | Main caveats |
|---|---|---|---|
| Input decoding and robustness | **High** | Adversarial v1: corrupted, truncated, disguised and huge inputs give typed errors, no crashes; deterministic results | Very large photos can still exhaust memory (B-13) |
| Offline operation | **High** | strace on Linux; macOS CI under `sandbox-exec (deny network*)`; the app states isolation only after a probe confirms it | Library use of the engine without the CLI is not covered by the proxy guard |
| Face detection and landmarks | **Moderate–high** | Held-out renders: detection 99.7 %, median core error 1.49 % IOD; real faces vs manual templates: eye/mouth points ~1–2 % of IPD, subnasale 2.8 %, menton 3.8 % | Ground truth is MediaPipe's own frontal placement, not anatomy; shape differences between people are under-reported (gain < 1) |
| Landmark uncertainty | **High (renders)** | 2-SD coverage 0.975 on fresh held-out data | Real-face inflation factor from London templates only |
| Head pose | **High** to 30°, **limited** beyond | Yaw MAE 0.80° (0–15°), 1.72° (15–30°) with EXIF | Coverage 0.72–0.86 in some bands from 30° |
| Camera distance | **High with trusted EXIF**, qualitative otherwise | Median 0.7 %, coverage 1.00; stale EXIF detected 5/5 | No number without EXIF (by design) |
| Perspective/pose normalisation | **Moderate, gated** | ENABLE only for validated measurement × condition pairs with trusted EXIF | Disabled without EXIF; worse in 17.5 % of dev pairs before gating |
| Measurements (ratios, angles) | **Moderate** | Single-photo 95 % intervals cover 0.87–0.98 on fresh held-out views | 0.866 under shared close-range bias; 11 measures not graded, 12 widened; mm disabled |
| Photo-quality detectors | **Moderate** | Synthetic sweeps; real-photo false-positive rates on studio photos (partly in-sample) | Warp/liquify not detected; several thresholds heuristic; colour casts weak without a reference |
| Profile analysis | **Moderate (dev)** | 0.2–0.7 mm key landmarks on renders; gate refused all 165 negatives (in-sample) | Real profiles without metric ground truth; 4.5 % of true London profiles refused; 60–75° views not refused |
| Multi-photo fusion | **Moderate** | v3: coverage 0.944, fused error below the median single photo | 0.855 when every photo shares a close-range bias; not a precision multiplier |
| Same-subject check | **Low–moderate** | Frontal pairs reliable (1 false "same" in 2,450 3DSK pairs) | Cross-pose often undecided; profiles unchecked (V2-09); re-calibration after V2-10 not independently re-validated |
| Video frame selection | **Moderate (dev only)** | Rendered head-turn clips | No real-video validation |
| 3D reconstruction | **Low** (orientation only) | Dev renders: −16–23 % 3D error with 2–5 views | One scan; focal poorly identified; never medical-grade |
| Overall aesthetic estimate | **Moderate as a description of two studio panels; low as a statement about a person** | Methodology held-out r = 0.66 [0.58, 0.73] (F 0.74, M 0.57), MAE 0.59 on the same two panels; v3 consistency checks pass | No external rated phone-photo validation; ~100 faces per sex, young, mostly white; individual raters agree with the panel only at r ≈ 0.52–0.61 |
| Retake guidance | **High (renders)** | Targeted the introduced error 15/15; error fell every time | Side shadow misattributed 3/15; reliability labels can fall when accuracy rises |
| Recommendations | **Safe by policy; usefulness unvalidated** | 0 policy violations in the audit; structure rules rarely fire | No user study; most styling rules are evidence class 4 (convention) |
| Simulations | **Labelled and contained; realism judged visually** | 0 changed pixels outside the edit mask in 326 runs; re-encoded copies refused | Full beards, beard removal, new haircuts not available; badge-removing crops defeat detection of subtle edits |
| Privacy controls | **High for exports and storage rules; moderate overall** | Strict exports contain no coordinates, EXIF, names or paths (adversarial v2) | No encryption at rest; originals kept by default |
| SwiftUI app | **Low–moderate** | Compiles on macOS CI; 90+ core tests; Swift↔engine integration passes | Never run interactively on a Mac; camera pitch sign unverified |

**Bottom line (from the validators):** geometry and its uncertainty are well validated on synthetic renders with
exact ground truth, and the refusal behaviour is correct. Real-face accuracy is only partly validated. The
aesthetic estimate's accuracy rests on the methodology team's own held-out evaluation on two rater panels.
Every output is an estimate with the stated interval, and absolute mm values stay disabled.
