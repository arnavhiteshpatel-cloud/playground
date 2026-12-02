# Adversarial audit v2 (Team 17, second pass)

Date: 2026-12-02. Supersedes the status column of `adversarial_audit_v1.md` (kept unchanged as the record of the
first pass). Same rules: engine exercised end to end in this Linux container; Swift app by code review only;
real-face images and outputs only in the git-ignored `validation/out/adversarial_audit/` (`v2/`, `runs_v2/`,
scripts in `scripts/`: `run_batch2.py`, `recompute_probe.py`, `privacy_scan.py`, `sim_registry_probe.py`,
`identity_calib_check.py`, `fast_sens_v2.py`).

## 0. Summary

Part 1 verified the fixes for every item left open after v1. Part 2 attacked the new code: recompute, the
same-subject check, the simulation fingerprint registry, the privacy scrubbing of geometry, and quality-driven
withholding.

| | critical | major | minor |
|---|---|---|---|
| v1 open items now verified fixed | 1 (B-01 photo/video core) | 4 (B-02, B-03, B-04, B-05) | 1 (B-07) |
| new findings, fixed here with regression tests | 0 | 5 (V2-01, V2-02, V2-03, V2-05, V2-07) | 3 (V2-04, V2-06, V2-08) |
| new findings, mitigated | 1 (V2-09: now a loud warning, no real check) | 0 | 0 |
| new findings, open | 0 | 1 (V2-10) | 5 (V2-11 to V2-15) |

Engine suite: see §5. `engine/tests/test_adversarial.py`: 51 tests (v1 35 + v2 16).

Most serious remaining issues:
1. **V2-09 (mitigated, still the weakest point of B-01)**: a side-profile photo is never checked against the
   frontal photos. A profile of *another* London subject was merged into subject 001's analysis: 22 measurements,
   which the profile values even replace. The engine now attaches an explicit warning to such inputs, but it cannot
   tell.
2. **V2-10 (major, open)**: the same-subject thresholds were calibrated on *plain* SigLIP embeddings, but the
   pipeline compares the *exposure-normalised* (`expnorm_v1`) embeddings. Measured on 102 London subjects (neutral
   vs smiling front):
   - **Same person:** 4.9 % of pairs are judged "different" (the calibration says about 2 %). For a two-photo set,
     that means a good analysis is withheld.
   - **Different people:** 5.2 % of pairs land in the "unconfirmed" band and are fused, with only a limitation
     note; another 0.7 % are judged "same".
3. Residual minor issues around simulation refusal: false refusals of real photos with a similar dark corner
   caption, crops that cut the badge off, and a poisonable registry lookup.

## 1. Verification of previously open items

| v1 id | claim to verify | test | result | status |
|---|---|---|---|---|
| B-01 photos | different people are not fused | 2 synthetic people (tpdne 1+2, 1+5), 2 London subjects (003+004), 3 people (1+5+13), 2 copies of one person + 1 other | Two-person sets → `qualitative_only` with "appear to show different people", `separate_analyses`, no score. The 2-same + 1-other set correctly excluded the other person (pairs 0.99 same, 0.42/0.43 different). **The 3-people set failed**: 5 vs 13 at 0.75 ("unconfirmed") formed a 2-of-3 "majority", excluded tpdne_1 (the best photo), and fused and scored two different people ("≈ 5.0") → V2-01, fixed. | fixed (+V2-01, V2-08) |
| B-01 video | a cut to another person is not merged | `two_people_video.mp4` (2 s / 2 s); `face_video.mp4` + other-person photo | The video module now detects "several people", switch at 2.0 s, and uses only the main person's frames. **But** with a 52/48 split the score was still "complete" (5.2) while the result itself said "No person dominates the video clearly" → V2-05, fixed. Video + other-person photo: the clip's 3 frames outvoted and excluded the photo → V2-08, fixed (votes per source). | fixed (+V2-05, V2-08) |
| B-01 profile | — | London front 001 + profile 002 | merged silently → V2-09 | mitigated |
| B-01 privacy | embeddings never leak | every `runs_v2/*/result.json` scanned for numeric arrays ≥ 64 and `*embed*` keys | none; only pairwise similarities (2 dp) | ok |
| B-02 | exposure normalisation; interval widens / score withheld on degradation | e2e rerun of the v1 degradation set; 34-face sweep (appearance model, `fast_sens_v2.py`); 20 everyday degradations of 4 real London faces | Very dark (×0.06): 4.7 vs 4.8 clean (was 5.5 vs 4.1). Heavy blur σ12, JPEG q3, noise σ15 and the bone-colourmap image are withheld with a retake reason. Tiny/upscaled faces score 5.0–5.1 with widened intervals (input-quality SD 0.16–0.32). Sweep Δz SD before → after: dark ×0.25 0.25→0.18 (mean +0.29→+0.14), ×0.1 0.46→0.19 (+0.46→+0.27), blur σ2 0.34→0.19, downscale-160 0.34→0.22, noise σ15 0.53→0.38, mirror 0.14→0.09. Everyday degradations of real faces (warm tungsten cast, noise σ6, 640 px q60 messaging copy, blur σ1, ×0.6 dim): 20/20 scored, max \|Δ\| 0.2 from the clean photo. Residual: ×0.1 darkness still biases +0.27 and the quality model's `dark` coefficient is 0, so that interval does not widen; a 1.37× horizontal stretch scores 4.2 vs 4.8 with no flag (V2-15). | fixed (residual minor) |
| B-02 "good photo withheld?" | normal photos are not withheld | 24 London neutral fronts (real, studio) + GAN controls + everyday set | 24/24 + 20/20 `complete`; GAN controls complete | ok |
| B-03 | re-encoded simulations refused (badge + hash registry) | `sim_registry_probe.py`: 3 kinds × (JPEG, half size, crop that cuts the badge, phone screenshot) | JPEG / half size / screenshot: all refused (badge 0.81–0.83, registry match). Crop that removes the badge: refused only for glasses (registry), **not** for hair colour or brows → V2-12. Original photo, q70 copy, same-setup re-shot and other person: all accepted. | fixed (residual minor V2-11/12/13) |
| B-03 deletion | deleting an analysis deletes its hashes | delete the analysis folder | `simulations/registry.json` lives in the analysis folder and goes with it; library analyses are never written to `simulation_index.json`. After deletion the re-encoded simulation is still refused by its visible badge only. | ok |
| B-04 | profile module does not invent values | `upside_down.jpg`, `cartoon_smiley.png` | `not_a_profile` ("no profile nose found", "no head silhouette"), 0 measurements, `insufficient` | fixed |
| B-05 | app delete during a running job (code review) | `AppModel.delete` / `deleteAllData` → `stopWritersBeforeDeleting` | Cancels the running analysis job, awaits its task and pending recompute, and waits until the engine acknowledges cancellations before deleting. **Not covered**: running `simulate` and `export` requests; the engine re-created the deleted folder for both → V2-07, fixed engine-side. | fixed (+V2-07) |
| B-06 | (not in the fix round) | cartoon smiley | still reported as "lateral/profile view" (no score) | open, minor |
| B-07 | recompute implemented; hostile overrides | `recompute_probe.py` via JSON-RPC | see V2-02 to V2-04 | fixed (+V2-02/03/04) |
| B-08 | community labels secondary + toggle; offensive never shown | engine `tier_labels`, Swift `CommunityTermPolicy` | Neutral label primary, community term secondary and captioned, Settings toggle (`showCommunityTierTerms`), blocked phrases from registry flags plus an embedded list. "Chadlite / Stacylite" and "LTN / LTB" remain by decision D-021 (`terminology.yaml` still flags them `offensive: false`). | accepted by decision |
| A-11 | no network at runtime | Linux: `strace -f -e connect,sendto` on `python -m aesthetica selftest` and `serve` (quick_check) with no proxy environment | only `connect(127.0.0.1:9)` (closed port); no DNS, no external address. macOS: `sandbox-exec -p '(version 1)(allow default)(deny network*)'` wrapper + EPERM probe (`EngineSandbox.verifyNetworkDenied`) reviewed; CI verification per coordinator. Library use without the CLI is still not covered (documented in `offline.py`). | ok |

## 2. New findings

| id | sev | area | repro | observed | expected | status / fix |
|---|---|---|---|---|---|---|
| V2-01 | major | same-subject check | `analyze([tpdne_1, tpdne_5, tpdne_13], female)` | Pairs 0.42 / 0.48 "different", 5–13 at 0.75 "unconfirmed". The greedy grouping made {5, 13} a 2-of-3 "majority", excluded tpdne_1 (the frontal-most, highest-resolution photo), then fused two different people: `partial`, "≈ 5.0". | Once a "different" pair proves the set mixes people, an unconfirmed group is not one person. | **fixed**: `fusion/identity.py` allows "majority" only when no pair inside the main group is "unconfirmed"; otherwise `no_majority` (separate analyses, no score). Test `test_V2_01_*` (a confirmed pair still outvotes a different third person). |
| V2-02 | major | recompute | 3-input analysis where img2 was excluded as another person; `recompute(dir, {"img2": {33: …, 263: …, 152: …}})` | Accepted; 55 measurements flagged `manual_override: true` ("Manual landmark overrides on img2: 55 measurement(s) recomputed") for corrections on the *excluded other person*. Any measurement not measured on the included inputs would have taken img2's value (`final.setdefault`). | Corrections only on inputs that are part of the combined result. | **fixed**: `_validate` rejects inputs listed in `same_subject_check.excluded` or used only for `separate_analysis`. Test `test_V2_02_*`. |
| V2-03 | major | recompute honesty | overrides: all 478 points at (0, 0); scrambled; eyes swapped left/right; chin moved above the eyes | All accepted. E.g. chin above eyes → `chin_height_proportion` 0.39 → 0.87 "measured" (moderate reliability), `chin_contour_angle_deg` 152° → 84°; eyes swapped → `brow_apex_position` −0.60 "measured". | Impossible anatomy is refused (and the reason given). | **fixed**: `_plausibility_problems` rejects overrides that collapse or explode the eye spacing (outside 0.5–2×), move a point more than 1× the eye spacing from its detection, swap left/right (canthi, mouth corners, face outline), or break the forehead > brows > eyes > nose > upper lip > chin order. Only relations that hold in the detected landmarks are enforced. Small corrections are still accepted. Tests `test_V2_03_*` (6 absurd cases + 1 legitimate). |
| V2-04 | minor | recompute robustness | 1e5 override keys; 1e5 unknown input ids; a 400-digit JSON integer coordinate | 15–16 MB error messages; the bigint gave `OverflowError` → −32603. | Bounded error; −32001 "must be finite". | **fixed**: at most 478 overrides per input; error lists the first 20 problems plus a count; OverflowError treated as non-finite. Test `test_V2_04_*`. |
| V2-05 | major | video honesty | `two_people_video.mp4` (two people, 2 s each) | `video.identity`: "several_people", main share 0.52, note "No person dominates the video clearly; check that the right person was analysed", yet `status: complete`, score 5.2. | No score when the subject is ambiguous (as for photos). | **fixed**: `pipeline._ambiguous_video_subject` withholds the score when a video used for the analysis has `several_people` and main share < 0.6 (the video module's own threshold); measurements of the main person are kept. Test `test_V2_05_*`. |
| V2-06 | minor | privacy | export with `include_landmarks=false` of multi-input and video analyses; `privacy_scan.py` matches every exported number against landmark and drawing-geometry coordinates | No landmark arrays or measurement geometry survive. **But** `inputs[].bbox`, `detection.other_faces[].bbox` and `videos[].selection.frames[].bbox` (face boxes = exact landmark extremes) do, and `manual_overrides.overrides` / `inputs[].manual_landmarks` (user-placed pixel positions; present in `result_manual.json`) were not covered. HTML: no SVG with coordinates. | No coordinates anywhere. | **fixed**: `report/privacy.py` also scrubs `bbox`, `manual_landmarks`, `manual_overrides.overrides`, and the `separate_analyses`, `manual_overrides` and `same_subject_check` sections. Test `test_V2_06_*`. |
| V2-07 | major | deletion | delete an analysis while a Style-Lab `simulate` or an `export` runs for it (the app's delete cancels only analyze/recompute) | `label.write_png` / `report._atomic` call `mkdir(parents=True)` and re-created `<analysis>/simulations/` (a simulated image of the user's face + its hash registry + JSON sidecar) or `<analysis>/exports/` inside a deleted analysis. | Nothing written after deletion. | **fixed (engine side)**: `simulate.dispatch._require_analysis_dir` before every file write; `report._atomic` refuses to re-create a missing analysis folder. Tests `test_V2_07_*`. App: also cancel or await simulate/export before deleting (open, Swift). |
| V2-08 | minor | same-subject voting | `[face_video.mp4 (person A), photo of person B]` | The clip's three frames outvoted and excluded the photo (one person per source, but three votes vs one). | Count one vote per source; one clip vs one photo of another person is ambiguous. | **fixed**: majority counted over distinct sources (`video_id` or photo); the pipeline passes `source`. Test `test_V2_08_*`. |
| V2-09 | critical → mitigated | same-subject check (profile) | London `neutral_front/001_03.jpg` + `neutral_left_profile/002_01.jpg` (different people) | `same_subject_check: not_run` (profile inputs are never passed to the check and >60° pairs are "unchecked"); 22 profile measurements of person 002 merged (lower-face proportion, thirds, nasal/chin angles; profile values replace frontal ones). Status `partial`, score 5.4 (same as with the correct profile). | Different people never fused silently. | **mitigated**: every merged profile input in a multi-input analysis gets a limitation "side-profile photo merged WITHOUT a same-person check …" and `inputs[].identity_check = "not_possible_profile_view"`. Test `test_V2_09_*`. **Open**: a profile-capable consistency check (London has front/¾/profile of each subject to calibrate on), or require an explicit "same person" confirmation in the app before merging profiles. |
| V2-10 | major | same-subject calibration | `identity_calib_check.py`: 102 London subjects, neutral vs smiling front (same person) and 5,151 neutral-front pairs (different people), centred cosine with the shipped thresholds | Thresholds were fitted on plain embeddings (`embeddings_siglipb16_loose.npz`), but the pipeline passes `aesthetic_features.embedding`, which is `expnorm_v1`. **Plain:** 3.9 % of same-person pairs judged "different", 1.0 % of different-person pairs "same", 7.3 % "unconfirmed". **Expnorm (what runs):** 4.9 % same→"different", 22.5 % of same-person pairs not confirmed, 0.7 % different→"same", 5.2 % "unconfirmed" — fused with only a note. | Thresholds calibrated on the embedding actually compared, with stated error rates. | **open** (methodology): recalibrate `T_DIFF`/`T_SAME` (and the cohort mean) on `expnorm_v1` embeddings, or compare plain embeddings for the identity check (computed in memory only). Decide the policy for "unconfirmed" pairs (currently fused with a note; withholding the score would cost about 20 % of genuine pairs). Report the measured FRR/FAR in the UI copy. |
| V2-11 | minor | simulation refusal (false positive) | real photo with a dark rounded caption in a corner reading "SIMULATOR" / "STIMULATION" / "SIMULATION" (no orange bar) | Refused as a simulation (badge NCC 0.66–0.76 ≥ 0.58). "EDUCATION" scored 0.579, 0.001 below the threshold. 177 ordinary photos (London, GAN, text-to-image) max 0.466; date stamps, "SAMPLE", "@user", Instagram/Shutterstock captions ≤ 0.42. | Real photos are never refused. | **open**: verify the orange accent bar (colour) at the matched location, or require badge **and** a second cue; state the refusal reason and offer "this is a real photo" in the app. |
| V2-12 | minor | simulation refusal (false negative) | crop of a simulation that removes the badge (top-left 86 %) | Glasses: refused (registry). Hair colour, brows: accepted as real photos. | Refused. | **open**: extend the crop windows / edit-region search (BENCHMARK s.13), or document the limit in the UI. |
| V2-13 | minor | registry poisoning | write `simulations/registry.json` (crafted entry: the victim photo's own window hashes and edit signature as `sig_sim`) up to 3 folders above a real photo | The real photo is refused (`registry_match`). Registries are trusted from any folder within 3 parents of the query and from `AESTHETICA_SIM_REGISTRY_DIRS`. | Only registries the app wrote. | **open** (low risk: needs write access next to the photo): restrict to the app library / index; sign entries. |
| V2-14 | minor | performance | `check_simulation` on a 1024² JPEG | 0.4–2 s per input (badge search over about 80 scales × 4 corners); runs in every `load_image`. | — | **open**: early exit on corner statistics; cache by file SHA. |
| V2-15 | minor | edit detection | `stretched_wide.jpg` (1.37× horizontal stretch) | Scored 4.2 (clean 4.8) with input-quality SD 0 and no flag (warp detection is not implemented). | Flag geometric edits or widen the interval. | **open** (known: warp detector disabled). |

## 3. Attacks on new code that found nothing

* **recompute**:
  - Wrong, unknown and traversal input ids, indices outside 0..477, negative or zero-padded indices, booleans, strings, NaN and ±Infinity literals, coordinates outside the image, empty or non-object overrides, unknown keyword arguments: all rejected with typed errors; nothing written; `result.json` never modified.
  - `analysis_dir` traversal: only folders that already contain a `result.json` are accepted, and only the fixed names `result_manual.json` / `overrides.json` are written there.
  - npz paths from `result.json` are confined to the analysis folder (`_load_npz` resolves and checks the parent).
* **Same-subject check**:
  - Never excluded the only usable photo of one person: a 256-px degraded copy plus the original, and four degraded copies, are all "same" (0.86–0.92).
  - A neutral front plus a ¾ view of one London subject is "same" (0.72, fo-class).
  - No embeddings in any result or export.
* **Quality-driven withholding**:
  - 24/24 real London fronts scored, as did all GAN controls and 20/20 everyday degradations (|Δ| ≤ 0.2).
  - Withholding happened only for heavy blur, JPEG q3, noise σ15, a bone-colourmap image, and (identity rules) mixed people.
* **Privacy**: strict JSON/HTML exports of a 3-input analysis, a video analysis and a real-face analysis contain no
  landmark-valued number except the face boxes (fixed, V2-06).
* **Network**: see A-11 above.

## 4. Fix log (this pass)

| id | files |
|---|---|
| V2-01, V2-08 | `engine/aesthetica/fusion/identity.py` (`_has_unconfirmed`, `_n_sources`); `engine/aesthetica/pipeline.py` (`source` per item) |
| V2-02, V2-03, V2-04 | `engine/aesthetica/measure/recompute.py` (`_excluded_inputs`, `_plausibility_problems`, `_raise_problems`, OverflowError) |
| V2-05, V2-09 | `engine/aesthetica/pipeline.py` (`_ambiguous_video_subject`; profile-merge warning + `identity_check`) |
| V2-06 | `engine/aesthetica/report/privacy.py` |
| V2-07 | `engine/aesthetica/simulate/dispatch.py` (`_require_analysis_dir`), `engine/aesthetica/report/__init__.py` (`_atomic`) |
| tests | `engine/tests/test_adversarial.py` (+16 tests) |

## 5. Test results

`cd engine && ../.venv/bin/python -m pytest -q`: **681 passed, 3 skipped, 0 failed** (end of this pass; includes other teams' concurrent additions). One adjusted expectation in v1 (`test_server` accepts −32602) is unchanged; no existing test needed changes in this pass.
