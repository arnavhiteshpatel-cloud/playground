# aesthetica.fusion — measurement-level multi-photo / multi-frame fusion

Owner: Multi-view team. Status: v0.1 (2026-12-02). All numbers below were measured in this container on the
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
   * τ² by the method of moments (DerSimonian–Laird form with effective df = n_eff − 1), iterated with h_i and μ
     from a weighted-median start (deterministic);
   * Var(μ) = wᵀ S w / (Σw)², S_ij = ρ_ij s_i s_j — the exact variance of the weighted mean under the correlation
     model, so **duplicates never shrink the interval** (ρ = 1 → unchanged); n_eff = (Σw)² / (wᵀρw) is reported;
   * outliers: leave-one-out z_i = (x_i − μ_−i)/√(v_i + Var(μ_−i) + τ²_−i); with ≥ 3 inputs the worst |z| > 3 is
     excluded, repeatedly, at most a third of the inputs. With 2 disagreeing inputs nothing is excluded: the
     disagreement is flagged, the more likely culprit is named and τ² widens the interval.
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

## Development results (`python -m aesthetica.fusion._dev_eval`; results/fusion_eval.*)
Set per identity (base, id01, id02, id03; 6 photos, full pipeline with TTA 8, no EXIF): frontal 50 mm @ 0.8 m, yaw
+10, yaw −10, yaw +20, pitch +20, frontal with a hand over the mouth. GT = the measurement formula on the GT 3D
landmarks (orthographic frontal geometry). Scored: 44 scale-free frontal 2D measurements per identity that were
measurable (176 identity × measurement pairs; each fused from 2–6 inputs, median 4). Ratios of absolute errors are
used because units differ between measurements.
| comparison | geometric-mean error ratio | median ratio | share fused ≤ comparator |
|---|---|---|---|
| fused / frontal photo alone | 0.996 | 1.02 | 0.43 |
| fused / median of the inputs | 0.77 | 0.98 | 0.54 |
| fused / worst input | — | 0.48 | 1.00 |
* 95 % interval coverage of the fused values: **0.886** (median |z| 0.60) — slightly below the 0.90–0.98 target of
  VALIDATION_PLAN §6.5; the per-input intervals inherited from the measurement module are not re-calibrated here.
* Same photo submitted twice: fused SD / single SD = **1.000** on all four identities (no artificial precision).
* No outlier was excluded in these sets: the measurement module already gates the pitch-20° and hand-occluded inputs
  for the affected measurements (they were used for 74 and 48 of 176 measurements, the frontal photo for all 176).
* **Honest reading**: on renders of one head, fusing near-frontal views (±10–20°) does not beat the frontal photo
  alone for the typical measurement — the remaining error is systematic and shared by views at similar poses
  (measured inter-frame error correlation ≈ 0.6 within 5° of yaw, video/README.md). Fusion protects against picking
  a worse input (−23 % vs the median input, never worse than the worst) and against inconsistent inputs, and
  reports the spread; it is not a precision multiplier.
* 5-photo pipeline run (base: yaw 0, ±10, 40, pitch 20): 37 of 39 multi-input measurements agree; the 2 that vary
  are attributed to the pitched photo ("photo 4 … deviates most (−0.156 fraction); likely due to pitch +15 deg
  (others ~−1 deg)"); the yaw-40 photo was used for 1 measurement (view complementarity); fusion stage 0.13 s.

## Limits
* Variance inflation factors per reliability class and ρ_sys are heuristics; the interval calibration of fused
  values has only been checked on renders of one head (dev), not on real photos.
* Explanations are associations with capture differences, not causal proof.
* The identity check cannot detect a different person whose proportions happen to match; it is not biometric.
* Measurement modules decide per-input validity (e.g. pose limits); fusion cannot rescue a measurement that every
  input marks `not_measurable`.

## Files
`fusion/__init__.py`, `fusion/core.py` (statistics), `fusion/fuse.py` (gating, explanations, report),
`fusion/_dev_eval.py` (dev evaluation, not used at runtime); tests `engine/tests/test_fusion.py`,
`engine/tests/test_fusion_pipeline.py`.
