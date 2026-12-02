# aesthetica.video — screening, tracking, per-frame quality and informative frame selection

Owner: Multi-view team. Status: v0.1 (2026-12-02). Benchmarks are on **synthetic** clips (see "Test material");
numbers are development measurements in a shared 4-core container, not validation.

## Contract
```python
va = aesthetica.video.analyze_video(path, max_frames=8, video_id="vid0", progress=cb, cancel=fn)
va.frames            # list[ImageInput] at full resolution (≤ 1920 px), kind "video_frame", ids "vid0_f00123"
va.selection         # Selection: .selected (FrameRecord with .bin, .reason), .frames (all screened), .clusters,
                     #            .ess_all / .ess_selected, .coverage, .notes
va.to_json()         # result["videos"][k]: meta, screening plan, timeline of every screened frame, selection, timing
sel = aesthetica.video.select_frames(frames, faces, poses, qualities, max_frames=8)   # ARCHITECTURE §8 signature
```
`pipeline.analyze` uses `analyze_video` for every video input (falls back to `io.load_video_frames` uniform sampling
if the module fails); each selected frame becomes an input whose `selection_reason` is the human-readable reason
below, followed by its fusion usage.

## Method
1. **Screening plan** (`decode.screening_plan`): stride = max(round(fps/6), ⌈n/240⌉) → at most 6 fps and at most 240
   screened frames, whatever the clip length; targets are stride-bin centres.
2. **Reduced-resolution decoding** (`decode.iter_screen_frames`): frames are converted and area-resized to a long side
   of 640 px immediately; `sequential` mode (`grab()` every frame, `retrieve()` only targets) for dense targets,
   `seek` mode (per-target `CAP_PROP_POS_FRAMES`) for sparse targets, ffmpeg CLI stream as fallback. Display rotation
   applied explicitly (io.video conventions). Full-resolution frames are never kept during screening.
3. **Cheap tracking pass** (`track.screen`): MediaPipe FaceLandmarker in VIDEO mode (tracking; re-detection only when
   the track is lost), ≤ 2 faces, subject = face continuing the track (bbox IoU); landmarks mapped to display px.
4. **Per-frame metrics** (fast, own implementations — `quality.assess` costs ≈ 1.4 s/frame and is run by the pipeline
   only on the selected frames): pose by fixed-focal PnP (geometry `fit_pose`, canonical model, warm start);
   sharpness = variance of Laplacian + Tenengrad on the inner face resampled to 48 px eye spacing, reported
   relative to the sharpest frame within ±15° yaw; motion = rigid-landmark speed in % of eye spacing per native
   frame; exposure (face luma, clipping); expression state from blendshapes (smile, open mouth, blink, brow raise,
   pucker; spec gates); **temporarily occluded regions**: per region (forehead, eyes, nose, mouth, chin, cheeks) a
   patch's (L − face L, a, b, edge energy) vs the robust median/MAD of frames within ±20° yaw, flagged at robust
   z > 4.5 unless the region is self-occluded by pose (MediaPipe keeps hallucinating plausible landmarks under a
   hand, so an appearance test is needed).
5. **Redundancy**: pairwise correlation ρ_ij = k_pose·k_expr·[0.5 + 0.5·exp(−|Δt|/0.5 s)] (same kernel as fusion);
   effective sample size ESS = (Σw)²/(wᵀρw); near-duplicates grouped by average-linkage clustering at ρ ≥ 0.6.
6. **Selection** (`select.select_frames`): quality = product of soft terms (relative sharpness, motion, expression,
   occlusion, size, exposure, pitch); hard rejections for no face / ambiguous subject / eye spacing < 25 px. Pose bins
   (yaw + = subject turned to their left): frontal |yaw| ≤ 10°, oblique 15–30° L/R, three-quarter 35–55° L/R,
   profile-ish ≥ 65° L/R (gap frames may fill an empty neighbouring bin, labelled "nearest available pose"). Greedy,
   deterministic: add the frame maximising bin value × (quality / best quality) × (1 − max ρ with chosen frames);
   bin values with diminishing returns: frontal 1.0 / 0.45 / 0.3, three-quarter 0.8, profile 0.7, oblique 0.6.
   Every chosen frame gets a reason; every other frame a rejection reason (near-duplicate of frame X, less sharp,
   motion, expression, occlusion, bin covered, …).
7. **Full resolution only for the chosen frames**: windows of ±2 frames around each choice are decoded at full
   resolution; the sharpest (> 2 % higher Laplacian variance at ≤ 128 px eye spacing) replaces the screened frame
   ("Locally refined: frame 120 (−2) is sharper at full resolution…").

Example reasons (synthetic head-turn clip):
*"Best frontal neutral frame; yaw −0 deg, pitch +0 deg; sharpness 73 % of the sharpest frame at a similar angle;
expression neutral (eyes appear closed throughout the clip); no occlusion detected; chosen over 5 near-identical
frame(s) that add little independent information."* —
*"Complementary view: three-quarter view, turned to the subject's left (~45 deg); yaw +54 deg, …"*

## Same-subject check across a clip
`video_identity` (called by `analyze_video` before selection; method, privacy rules and measured behaviour in
fusion/README.md "Same-subject check"): sample frames are embedded in memory only, like-for-like poses compared, and
frames of anyone other than the person visible longest are rejected with a reason; `result["videos"][k]["identity"]`
lists the status, switch times and notes (never embeddings). The tracker also starts a new segment after a face gap
or a jump of the face box, so cuts are sampled.

## Measured results (`python -m aesthetica.video._dev_bench`; results/video_bench.json)
All timings in this container while it was shared with other teams' jobs (load average 49-61 on 4 cores during
the runs), so they are pessimistic and noisy; OpenCV/BLAS threads limited to 2.

**Runtime of `analyze_video`** (screening + selection + full-resolution windows; max_frames 8):
| clip | frames | screened | decode (screen) | landmarks | metrics | selection | full-res windows (40 frames) | total |
|---|---|---|---|---|---|---|---|---|
| head turn, 720×1280, 12 s (base) | 360 | 72 (6 fps) | 1.00 s | 1.71 s | 0.81 s | 0.05 s | 0.73 s | **4.75 s** |
| head turn, 720×1280, 12 s (id03) | 360 | 72 | 0.84 s | 1.54 s | 0.75 s | 0.09 s | 0.55 s | **4.11 s** |
| long clip, 1080×1920, 2 min | 3600 | 240 (2 fps) | 23.4 s | 6.37 s | 3.46 s | 1.00 s | 1.76 s | **38.2 s** |
| 2D-warp synthetic (LABELLED), 150 frames | 150 | 30 | 0.86 s | 0.53 s | 0.43 s | 0.01 s | 0.79 s | **2.83 s** |
The selected frames then go through the full per-input analysis (TTA 8, segmentation, quality, measurement:
≈ 2.5–3 s per frame unloaded per engine/README; see the end-to-end run below).

**End-to-end** `pipeline.analyze` on the 12 s head-turn clip (id03, 8 frames, TTA 8, load average ≈ 60): 82 s in
total — screening + selection + full-res windows ≈ 11 s, per-frame analysis of the 8 frames ≈ 50 s, multi-view
reconstruction 15.4 s, fusion 0.2 s. The per-frame quality module marked the profile region unusable in every
frame, so facial convexity / nasomental / nasofacial angles came only from the multi-view reconstruction:
168.4 ± 4.1°, 129.7 ± 5.4°, 33.5 ± 4.5° vs GT 171.5°, 129.2°, 32.6° (this clip is part of the dev data used to set
the reconstruction's error floors, so it is not an independent check).

**Decoding modes** on the 2-min 1080×1920 H.264 clip (GOP 60), seconds to deliver the screened frames at 640 px:
| stride (targets) | sequential grab/retrieve | per-target seek | ffmpeg CLI pipe | naive: decode + RGB-convert every frame |
|---|---|---|---|---|
| 5 (720) | 17.5 | 160.9 | 9.4 | 26.5 |
| 15 (240) | 10.8 | 54.9 | 10.4 | 30.8 |
| 60 (60) | 17.4 | 6.4 | 16.3 | 33.9 |
Seek costs ~0.1–0.2 s per target (keyframe + forward decode), so it only pays when the stride approaches the GOP
length; `SEQ_MAX_STRIDE` was set to 48 from this table (≈ clips longer than 6.4 min at 30 fps use seek). The ffmpeg
pipe (multi-threaded decoder) was up to 1.9× faster than OpenCV sequential at dense strides but is only a fallback
because the CLI may not ship with the app. Screening never holds full-resolution frames.

**Screening accuracy / selection on the rendered head-turn clips** (exact GT pose per frame):
* screening pose (fixed assumed focal, canonical model): MAE yaw 3.0° / 3.1°, pitch 1.4° / 1.5° (base / id03);
  |yaw| is under-estimated near the extremes (e.g. 53.6° est. at 60° true, −45.9° at −54.3°).
* temporary occlusion (hand over the mouth, frames 30–44): flagged on 6/6 screened occluded frames (mouth z 9–12);
  false-positive frames 1/131 (a "chin" flag at yaw ≈ −50°). On the 2D-warp clip cheek regions were flagged in
  several frames (warp-stretched texture) — the test is sensitive to texture changes that are not occluders.
* camera-shake frames (9 px motion blur): relative sharpness 0.50–0.53 vs median 0.75–0.79 for clean frames.
* selection (8 frames): base — frontal ×3 (true yaw 0.6, −0.9, 0.0°), three-quarter left 60°, oblique left 25.5°,
  three-quarter right −54.3/−55.8°, oblique right −22.1°; none of the occluded or shaken frames was chosen (both
  identities). ESS of all screened face frames 6.5 vs 4.7 for the 8 chosen ones (the frontal frames are correlated).
* 2-min clip: 240 screened frames → 190 near-duplicate clusters, ESS 7.3 — the clip repeats the same head turn
  10×, and the correlation model recognises that the extra minutes add little independent information.

**Inter-frame error correlation** (validates the fusion/selection correlation kernel): errors of 8 raw 2D ratio
measurements vs GT on 35 near-frontal frames (|yaw| ≤ 20°, TTA 1, every 3rd frame), uncentred correlation between
frame pairs: Δyaw 0–2°: 0.63 (115 pairs) · 2–5°: 0.74 (92) · 5–10°: 0.50 (88) · 10–20°: 0.19 (240) · 20–40°: −0.59
(60). The model kernel (ρ_sys 0.5 × pose kernel × time term), evaluated on exactly these pairs, predicts 0.59 · 0.58 ·
0.50 · 0.33 · 0.11: good agreement up to 10°, conservative (over-estimates correlation) beyond. Errors at the same
pose are strongly correlated, so averaging many video frames does not shrink the error like
1/√n (renders: no sensor-noise diversity beyond the added noise/compression; real videos may differ).

## Test material
* `video/_dev_synth.py head_turn`: 360 frames (12 s @ 30 fps, 720×1280) rendered from the harness head scan
  (DEVELOPMENT identities base and id03), front-camera geometry (26 mm-eq, 0.45 m), 1.5 s frontal hold, yaw sweep
  0→+60→0→−60→0° over 10 s (peak 38°/s) with ±4° nod, noise σ 2, angular-speed motion blur (1/60 s), a camera-shake
  burst (frames 20–25, 9 px blur), a hand over the mouth (frames 30–44), libx264 CRF 23, GOP 60. Exact per-frame
  pose and GT landmarks are stored next to it (git-ignored `validation/out/multiview_dev/`).
* `_dev_synth.py long`: the same clip concatenated to 2 min and upscaled to 1080×1920 (runtime benchmark).
* `_dev_synth.py warp` — **LABELLED SYNTHETIC 2D WARP**: one StyleGAN still from `data/dev_faces` animated by a
  piecewise-affine landmark warp (pseudo yaw ±25°); exercises decoding/tracking/selection on photographic texture,
  not real head rotation. Kept outside tracked folders.

## Limits
* Benchmarks use renders (one head scan, closed eyes, no real expressions/blinks) and one 2D-warp clip; selection
  thresholds (soft terms, bins, ρ kernel) are design choices, not fitted to real videos.
* Screening pose uses one assumed focal length (device prior median); yaw is under-estimated at large angles.
* The occlusion test needs ≥ 4 comparable frames at a similar yaw; occluders present throughout the clip are not
  "temporary" and are left to `quality.assess` on the selected frames. A hand of exactly skin colour and texture
  would only be found by its edges.
* Profile bins (≥ 65°) are rarely filled: MediaPipe loses the face beyond ~60–70°.
* Seek accuracy depends on the container/codec (OpenCV `CAP_PROP_POS_FRAMES`); verified with H.264 MP4 only.

## Files
`video/__init__.py` (analyze_video), `decode.py`, `track.py`, `select.py`; dev-only `_dev_synth.py`,
`_dev_bench.py`; tests `engine/tests/test_video.py`, `engine/tests/test_fusion_pipeline.py` (video end-to-end).
