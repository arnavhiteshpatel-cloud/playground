# aesthetica.fusion — measurement-level multi-photo / multi-frame fusion

Owner: Multi-view team. Status: v0.2 (2026-12-02; interval calibration revised after validation v2). All numbers below were measured in this container on the
**DEVELOPMENT** split of the validation harness (renders of one CC-BY head scan + 3 synthetic deformations; closed
eyes) — they are development evidence, not validation. The held-out split was not used.

## Contract
```python
fused = aesthetica.fusion.fuse(per_input)                          # list[MeasurementResult]   (ARCHITECTURE §8)
fused, report = aesthetica.fusion.fuse_with_report(per_input)      # + consistency report (result["fusion"])
```
`per_input` = list of `{input_id, measurements: [MeasurementResult], face, pose, normalized, quality, kind, summary,
video_id, timestamp_s}` as built by `pipeline.analyze`; a pseudo-input of `kind="reconstruction"` (multi-view 3D) is
accepted and only ever used for profile/3D measurements (currently facial convexity, nasofacial and nasomental
angles — the ones the multi-view reconstruction measurably improved on dev data; reconstruct/README.md).
Output measurements keep the §4 shape; `per_input` lists **every** input with `value, sd, method, weight,
excluded_reason` plus `status, reliability, view_class, yaw, z` (leave-one-out z-score).

## Principles
1. **Independent per-input analysis first** (pipeline per-input stages; nothing from one input influences another
   input's landmarks, pose or measurements — no anchoring).
2. **Fusion only at the measurement level.** Overall ratings are never averaged across photos: the aesthetics stage
   runs once on the fused measurements.
3. **View complementarity** (registry `view`/`dims`):
   * frontal 2D measurements use frontal/near-frontal inputs with `measured`/`corrected` values; oblique inputs that
     only offer the unvalidated frontalised fallback are excluded when frontal evidence exists (reason recorded);
   * profile/3D measurements use the best evidence tier present: profile view (|yaw| ≥ 60°) > multi-view 3D
     reconstruction > oblique (30–60°) > near-frontal (depth inferred by the landmark model);
   * `any`-view measurements use all inputs.
4. **Reliability gating & weighting**: `not_measurable`/`unavailable` inputs are excluded with the input's own reason;
   for *weighting* variances are inflated by reliability class (high ×1, moderate ×2, low ×4 — a documented
   heuristic, not fitted); the *reported* SD uses the inputs' own SDs (so a single or duplicated input keeps its SD);
   an input without an SD gets 2× the largest SD of the others (or 10 % of |value|) and a note.
5. **Correlation-aware robust inverse-variance weighting** (`fusion/core.py`):
   * model x_i = μ + b_i + e_i, e_i ~ N(0, v_i), b_i ~ N(0, τ²), corr(e_i, e_j) = ρ_ij;
   * weights w_i = h_i / ((v_i + τ²)·c_i), with c_i = Σ_j ρ_ij (redundancy: k near-identical inputs share one
     input's weight) and h_i the Huber weight (k = 1.5) of the standardised residual;
   * τ²: DerSimonian–Laird on the inputs' **stated** SDs over all used inputs (no Huber down-weighting, so a
     disagreeing input cannot hide heterogeneity; df = equal-weight n_eff − 1); μ by Huber IRLS from a
     weighted-median start (deterministic);
   * interval (v0.2, after independent validation v2 found coverage 0.85 on mixed-quality held-out sets):
     Var(μ) = max(Var_RE, Var_FE·max(1, R_B²), Var_jackknife), then SD × 1.2 when distinct evidence was combined
     (n_eff > 1.05), then floored at the systematic SD of the most-weighted input. Var_RE = wᵀSw/(Σw)² with
     S_ij = ρ_ij s_i s_j, s_i = √(v_i + τ²) (exact under the correlation model, so duplicates never shrink the
     interval); R_B² = Q/df is the Birge ratio (inputs disagreeing beyond their stated SDs); Var_jackknife =
     (m−1)/m Σ(μ_−i − μ̄)² is the leave-one-input-out spread; the systematic SD = max(√0.5·SD, explicit pose-drift /
     absolute-scale terms the measurement module reports) — systematic errors (perspective, pose drift) do not average
     out across photos taken the same way. The ×1.2 factor is an **empirical calibration on the development
     mixed-quality sets** (table below); every widening step is named in `reasons`;
   * n_eff = (Σw)² / (wᵀρw) is reported;
   * outliers: leave-one-out z_i = (x_i − μ_−i)/√(v_i + Var(μ_−i) + τ²_−i); with ≥ 3 inputs the worst |z| > 3 is
     excluded, repeatedly, at most a third of the inputs. With 2 disagreeing inputs nothing is excluded: the
     disagreement is flagged, the more likely culprit is named and the interval widens (τ², Birge, jackknife).
6. **Correlation model** (`correlation_matrix`): identical files (same SHA-256) ρ = 1; otherwise
   ρ = k_pose·k_expr·[ρ_sys + (1 − ρ_sys)·exp(−|Δt|/0.5 s)] for frames of one video and k_pose·k_expr·ρ_sys for
   separate photos, k_pose = exp(−½[(Δyaw/15°)² + (Δpitch/10°)² + (Δroll/15°)²]),
   k_expr = exp(−½(|Δblendshapes|/0.25)²), ρ_sys = 0.5 (ROBUSTNESS_SPEC C10 default). Checked on the rendered
   head-turn video (video/README.md): measured error correlation 0.63 / 0.74 / 0.50 / 0.19 for Δyaw 0–2 / 2–5 /
   5–10 / 10–20° vs 0.59 / 0.58 / 0.50 / 0.33 predicted by this kernel for the same frame pairs. A reconstruction
   pseudo-input gets ρ = 0.15 with every photo (it re-uses their landmarks).
7. **Explanations**: each outlier/disagreement is attributed by comparing the input's capture conditions with the
   other inputs — pitch, yaw, roll, camera distance, smile/open mouth/eye closure/brow raise (blendshapes), excess
   blur, resolution, and the regional reliability of the measurement's regions — each difference scaled by a
   materiality threshold (8° pitch, 10° yaw, 0.2 smile, …) and by the measurement's registry sensitivity level.
   Example produced on dev renders (5 photos incl. one at pitch +20°):
   *"photo 4 (…png) deviates most (−0.156 fraction); likely due to pitch +15 deg (others ~−1 deg)"*.
   If nothing differs: *"no obvious difference in capture conditions — possibly a landmark localisation error;
   inspect this input"*.
8. **Single input**: the measurement module's results pass through unchanged (only the report is added).
9. **Status / reliability of a fused value**: best status among the used inputs (corrected > measured > estimated);
   reliability = the best used input's class, downgraded one level when inputs are heterogeneous (I² > 50 % and
   Q-test p < 0.05). Never upgraded by fusion.

## Consistency report (`result["fusion"]`)
`summary` (human-readable lines), `agree` (measurement ids consistent within uncertainty), `vary` (id, spread SD vs
expected SD, I², Q-test p, likely reasons), `outliers` (input, measurement, value, consensus, z, explanation,
action excluded|flagged), `most_informative` (measurement → input with the largest weight), `inputs` (per input:
label, view, counts used / excluded by view / not measurable / outlier, measurements it is most informative for),
`identity_check` (shape consistency: RMS of the leave-one-out z over all measurements; an input with RMS z > 2.5
and > 30 % of |z| > 2 is flagged "check that it shows the same person / neutral expression / comparable pose" —
**not face recognition, thresholds uncalibrated**, flag only, never auto-excluded), `correlation_model` (parameters
and the matrix used).

## Same-subject check (audit B-01; `fusion/identity.py`)
**Privacy (binding): this is NOT identity recognition.** The appearance embedding of each input (the SigLIP-B/16
embedding the methodology module already computes in memory, `aesthetics.input_features`, or computed the same way
for inputs that lack it) is compared **only with the other inputs of the same analysis**. Embeddings live in memory
for the duration of the analysis, are never written to result.json, logs or disk, and are never compared with
anything else (no gallery, database or enrolment). result.json receives only rounded pairwise similarities among the
user's own inputs and the decision; the limitations always state this.

* Score: centred cosine cos(e_i − m, e_j − m), m = mean embedding of 100 3DSK neutral portraits (`_cohort_mean.py`,
  an average over 100 people). View-pair classes: frontal (|yaw| ≤ 20°) / oblique (≤ 60°); profile views are not
  compared. Verdict per pair: different (< T_diff), unconfirmed, same (≥ T_same).
* Photo sets: inputs (best quality first) join the first group with no "different" member. One group → consistent;
  largest group > half → **majority**: the other inputs are excluded from reconstruction, fusion and scoring
  ("appears to show a different person …", in `inputs[].selection_reason` and limitations); otherwise **no clear
  majority** → `separate_analyses` (each input's own measurements), no combined measurements, no reconstruction,
  overall score withheld ("These photos/frames appear to show different people …"), status `qualitative_only`.
* Video (`video.video_identity`): ≤ 24 sample frames (tracker-segment starts + evenly spaced) are embedded in memory;
  only like-for-like poses are compared (|Δyaw|, |Δpitch| ≤ 15°, same side); temporal continuity is the default and
  a change needs positive evidence (every comparable earlier sample "different"); groups that agree when compared
  are merged; the person visible in most face frames is kept, frames of other groups are rejected ("appears to show
  a different person than the main subject of the video"), single deviating samples (occlusion/blur) only mark
  their frames as uncertain. Result: `videos[k].identity` (no embeddings).
* Secondary cue: frontalised rigid-shape difference (% eye spacing); weak (London AUC 0.72 different-vs-same frontal)
  and decisive only when no embedding is available (rarely flags anything).

**Calibration on the London face set** (102 people, studio photos; `_dev_identity_calib.py`). Since audit v2
(V2-10) the thresholds and the cohort mean are calibrated on **exactly the embedding the pipeline compares** — the
exposure-normalised (`expnorm_v1`) SigLIP embedding of `aesthetics.input_features` (the research cache is verified
equal to fresh embeddings, max |diff| 0) — and `fusion/identity_calibration.json` records that embedding pipeline
(`identity.embedding_pipeline()`: model + file SHA-256, crop geometry, flip averaging, pre-processing and its
constants → id `5f26e76ff3dbd167`). `_cohort_mean.py` carries the same id. A test fails, and every result carries a
note, if the pipeline in use differs. Pairwise rates, in-sample (split-half by identity in brackets):
| view pair | AUC | T_diff | same judged "different" (FRR) | different not separated (FAR) | T_same | same "unconfirmed" | different judged "same" |
|---|---|---|---|---|---|---|---|
| frontal–frontal (neutral vs smiling) | 0.994 | 0.672 | 2.0 % (5.9 %) | 5.4 % (4.1 %) | 0.778 | 9.8 % | 1.0 % |
| frontal–3/4 | 0.974 | 0.444 | 2.2 % (3.2 %) | 16.4 % (15.0 %) | 0.665 | 45.8 % | 1.0 % |
| 3/4 left–3/4 right | 0.996 | 0.785 | 2.9 % (2.9 %) | 4.6 % (3.8 %) | 0.843 | 2.9 % | 1.0 % |
"Different not separated" = judged "same" or "unconfirmed" (unconfirmed pairs are combined with a plain-language
limitation telling the user to include only photos of one person). Set-level outcomes with the shipped rules
(102 identities each): one person, 2 frontal photos: kept together 100/102; one person, frontal + 3/4: 102/102; one
person, 3 photos: 98/102 (3 had one genuine photo excluded, 1 withheld); two people, frontal: separated 97/102; two
people, frontal + 3/4: separated 84/102; intruder added to two photos of one person: excluded 88/102, analysis
withheld 11/102 (majority held together only by "unconfirmed" pairs is not accepted, V2-01), missed 3/102.
London is a hard case for FAR (same studio, framing and lighting for everyone) and an easy case for FRR (same
session); real photos of one person taken on different days will be less similar (higher FRR, not measured).
Example: London subjects 001 vs 002 (frontal) score 0.70 → "unconfirmed" → combined with the warning (a FAR case).
Engine dev faces (11 StyleGAN portraits, not London), re-checked with the current pipeline: different people
separated in 50/55 pairs (audit cases: tpdne_1 + tpdne_2 similarity 0.58 → withheld; tpdne_1 + tpdne_5 → withheld;
tpdne_1 + tpdne_5 + tpdne_13 → withheld; tpdne_1 + its JPEG-20 copy + tpdne_2 → tpdne_2 excluded); the same image
darkened / blurred (σ 3 px) / mirrored / JPEG-20 / downscaled / rotated-cropped kept together in 66/66.
**Profile views are not checked** (audit V2-09): a side-profile photo merged into a multi-photo analysis always
gets the limitation "Only include photos of the same person … merged WITHOUT a same-person check … If it shows
someone else, remove it and run the analysis again." and `inputs[].identity_check = "not_possible_profile_view"`.
Video (dev clips): a cut from one person to another (two labelled 2D-warp clips of different StyleGAN faces, cut at
5.0 s) detected at 5.2 s and the second person's frames excluded; no false split on the rendered head turns (base,
id03, ±60° yaw), the 2-min clip or the 2D-warp clip. The identity step took 12–25 s per clip with the container
under heavy load (SigLIP on CPU, ≤ 24 samples × 2 crops).

## Development results (`python -m aesthetica.fusion._dev_eval cache|eval`; results/fusion_eval.*)
Each development item is analysed once by the full pipeline (TTA 8, no EXIF) and sets are fused offline (identical
to multi-input `analyze`, since inputs are analysed independently). Dev analogues of the validation team's sets
(identities base, id01–03): **orig6** = frontal 0.8 m, yaw ±10, yaw +20, pitch +20, frontal with a hand over the
mouth; **mixed_quality** = frontal, yaw +20, 26 mm at 0.30 m, pitch +20; **mixed_quality2** = frontal, yaw +30,
26 mm at 0.25 m, pitch +10; **moderate** = yaw ±10, pitch −10, dolly 1.0 m. GT = the measurement formula on the GT
3D landmarks (orthographic frontal geometry); scored: frontal scale-free measurements fused from ≥ 2 inputs.

| set (n) | fused ci95 coverage: v0.1 → v0.2 | single-photo coverage | fused SD / median single SD (v0.2) | error ratio fused / frontal (geo-mean) | fused / median input |
|---|---|---|---|---|---|
| orig6 (176) | 0.886 → **0.949** | 0.957 | 0.66 | 1.01 | 0.78 |
| mixed_quality (176) | 0.847 → **0.920** | 0.872 | 0.87 | 1.40 | 0.84 |
| mixed_quality2 (176) | 0.869 → **0.926** | 0.844 | 0.90 | 1.47 | 0.93 |
| moderate (169) | 0.941 → **0.959** | 0.965 | 0.70 | 0.68 | 0.68 |
Ablation (coverage mixed / mixed2): Birge + jackknife + floor without ×1.2: 0.875 / 0.881; ×1.2 alone:
0.898 / 0.903; all: 0.920 / 0.926. The misses are dominated by measurements where every input shares the same bias
(single-photo coverage on the missed rows 0.51 — the per-input intervals themselves under-cover for the close selfie
and pitched photos), which no between-input statistic can detect; hence the empirical factor. Fused values (and
errors) are unchanged by v0.2; only intervals widen. Same photo twice: SD ratio 1.000 on all identities (×1.2 is
not applied when n_eff ≤ 1.05). In the mixed sets the fused value is worse than the frontal photo alone (×1.4)
because the close selfie and the pitched photo carry correlated perspective/pose bias; it is still better than the
median input. This calibration used DEVELOPMENT data; the held-out check belongs to the validation team.

## Limits
* Variance inflation factors per reliability class, ρ_sys, the systematic share 0.5 and the ×1.2 calibration
  factor are heuristics/dev-fitted; interval calibration has only been checked on renders of one head (dev), not on
  real photos. Bias shared by every input (e.g. all photos taken at arm's length) is undetectable from their spread;
  it is covered only by the per-input intervals, the floor and the empirical factor.
* Explanations are associations with capture differences, not causal proof.
* Same-subject check: pairwise FAR 5–7 % for frontal pairs and ~24 % for frontal-vs-3/4 pairs on London studio
  photos; it reduces but does not eliminate the risk of mixing people (the user is told which inputs were excluded and
  why). Profile views are not checked. Without the appearance model only the weak shape cue is available. The older
  measurement-based `identity_check` (RMS leave-one-out z) remains as an extra, weaker signal.
* Measurement modules decide per-input validity (e.g. pose limits); fusion cannot rescue a measurement that every
  input marks `not_measurable`.

## Files
`fusion/__init__.py`, `fusion/core.py` (statistics), `fusion/fuse.py` (gating, explanations, report),
`fusion/_dev_eval.py` (dev evaluation, not used at runtime); tests `engine/tests/test_fusion.py`,
`engine/tests/test_fusion_pipeline.py`.
