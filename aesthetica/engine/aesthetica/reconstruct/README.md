# aesthetica.reconstruct — face mesh export and multi-view 3D refinement

Owner: Multi-view team. Status: v0.1 (2026-12-02). Accuracy numbers are measured on the **DEVELOPMENT** split of
the validation harness (renders of one CC-BY head scan + 3 smooth deformations, GT = MediaPipe-semantic landmarks
back-projected onto the scan; closed eyes). They are development evidence only; the held-out split was not used.
**The mesh is never a medical-grade scan.**

## Contract
```python
summary, pseudo = aesthetica.reconstruct.build_reconstruction(records, out_dir, options, cancel)
# records: [{input_id, img, face, pose, kind, video_id}] of analysed inputs -> result["reconstruction"]
res = aesthetica.reconstruct.refine(views)          # bundle adjustment (multiview.py)
```
`result["reconstruction"]` (ARCHITECTURE §4 + additions): `available, method, mesh_path` (JSON, relative to the
analysis dir), `obj_path`, `observed_vertex_mask` (478 bool: image evidence in ≥ 1 view), `depth_observed_mask`
(triangulated), `vertex_flag_counts`, `flag_legend`, `median_vertex_sd_mm`, `n_views`, `views` (refined yaw/pitch/
roll, focal, reprojection RMSE per input), `scale_source`, `focal`, `units: "mm"`, `frame`, `medical_grade: false`,
`caveats`, `multi_view`, `seconds`.

## Mesh export (`mesh.py`) — for the SwiftUI SceneKit viewer
* Topology: MediaPipe 478 points; faces = the 852 triangles of `FACE_LANDMARKS_TESSELATION` (grouped from the 2556
  directed edges, embedded in `_tessellation.py`, equality with MediaPipe checked by a test) + 8 iris-disc triangles
  = 860 faces, consistently oriented (no repeated directed edge), counter-clockwise from the front.
* Frame: x = subject's left (viewer's right), y = up, z = out of the face; origin = midpoint of the palpebral-fissure
  centres; millimetres (SceneKit's right-handed y-up convention).
* JSON (`reconstruction/face_mesh.json`, format `aesthetica.face_mesh/1`): `vertices`, `faces`, `vertex_flags`
  (0 inferred / 1 observed_2d / 2 observed_3d), `flag_legend`, `flag_colors_rgb`, `vertex_sd_mm`,
  `vertex_depth_sd_mm`, `contour_vertex` (face-oval silhouette points), `observed_vertex_mask`,
  `depth_observed_mask`, `flag_counts`, `medical_grade: false`, `caveats`, `method`, `scale_source`, `views`,
  `diagnostics`. OBJ (`face_mesh.obj`) with flag colours as `v x y z r g b` and the caveats as comments.
* Flags: a vertex is *observed* in a view when its self-occlusion visibility ≥ 0.5; `observed_3d` = seen in ≥ 2 views
  whose rays differ by ≥ 10°; `observed_2d` = seen in ≥ 1 view (depth from the prior); `inferred` = never seen.

## Multi-view refinement (`multiview.py`)
Joint Levenberg–Marquardt over the 478×3 shape, per-view pose (Rodrigues + translation) and one log-focal per
camera group (frames of one video share it; each photo has its own), with
* reprojection residuals weighted by visibility (clip((vis − 0.3)/0.4)), TTA variance + (1.5 % IOD)² detector floor,
  face-oval contour points ×0.25, Huber IRLS (k = 3σ);
* shape prior: deviation from the scaled MediaPipe canonical face, σ 8 mm per coordinate (iris 4 mm), plus a
  graph-Laplacian smoothness prior on that deviation (σ 1.5 mm) — the statistical prior that fills unobserved parts;
* focal prior from the geometry module's posterior (EXIF: 3 %); scale gauge: eye-fissure-centre spacing fixed to the
  iris-derived scale when the geometry iris gate passed, else 63.0 mm (canonical average) — monocular views fix the
  shape only up to scale;
* solver: Schur complement (sparse LU of the shape block, dense pose/focal block); covariance = Gauss–Newton inverse
  (3×3 per vertex, inflated by the residual variance factor; a lower bound that ignores model error).
Single input (or < 10° yaw span): the same machinery with one view = observed image positions + prior depth
(`single_view_prior_v1`), flagged accordingly.

## Measured results (DEVELOPMENT split; `python -m aesthetica.reconstruct._dev_eval eval`, results/multiview_eval.*)
Views: dev `yaw_sweep` renders (50 mm-eq, 0.8 m, 960×1280, no EXIF → focal from the geometry prior), identities
base/id01/id02/id03; detection with TTA 8; values are means over the 4 identities of per-identity medians over the
harness `stable_core` landmarks (367, non-eye, non-silhouette) after similarity alignment to GT. "video" = the
rendered head-turn clips (26 mm-eq, 0.45 m, noise, motion blur, H.264; identities base and id03) through
`video.analyze_video` (8 selected frames) → per-frame TTA-8 analysis → BA with one shared focal.

**3D landmark error (mm)**
| input | 3D median | 3D p90 | depth median | lateral median |
|---|---|---|---|---|
| 1 photo (yaw 0): geometry.normalize_face (canonical depth) | 1.91 | 4.95 | 1.66 | 0.65 |
| 1 photo (yaw 0): MediaPipe 3D (normalize_mp3d) | 2.10 | 5.28 | 1.57 | 0.93 |
| 1 photo (yaw 0): BA single view (= exported single-view mesh) | 1.98 | 4.85 | 1.68 | 0.70 |
| 2 photos (−20°, +20°) BA | **1.60** | 3.73 | 1.24 | 0.68 |
| 2 photos (0°, +30°) BA | 1.67 | 4.26 | 1.35 | 0.59 |
| 3 photos (−30°, 0°, +30°) BA | **1.52** | 4.09 | 1.28 | 0.58 |
| 5 photos (−40…+40°) BA | 1.59 | 3.92 | 1.29 | 0.64 |
| 5 photos (−60, −30, 0, 30, 60°) BA | 1.70 | 4.91 | 1.45 | 0.54 |
| 13 photos (−60…+60°, 10° steps) BA | 1.67 | 4.66 | 1.44 | 0.60 |
| head-turn video, 8 selected frames, BA (2 ids) | 1.80 | 4.30 | 1.47 | 0.70 |
| head-turn video, best frontal selected frame only (2 ids) | 2.17 | 4.70 | 1.65 | 1.07 |
Multi-view refinement lowers the median 3D error by 16–23 % and the depth error by 20–26 % (2–5 views within ±40°)
vs the single-view mesh of the frontal photo; the video gives −17 % (3D) / −11 % (depth) vs its own best frontal
frame. Adding ±50–60° views does *not* help further (landmark semantics drift at large yaw). Sharing one focal or
giving the true focal (EXIF-like) changed the 3D error by ≤ 0.1 mm. **Focal recovery is poor**: yaw-sweep BA
estimates 973–1666 px (median 1136) vs the true 1849 px; on the videos 681–733 px vs the true 882 px (single frame:
951–959 px) — multi-view does not make the focal identifiable at 0.45–0.8 m with MediaPipe landmarks (cf. spec V9);
use EXIF when available.

**Derived measurements** (mean |error| over identities; profile/3D quantities from the 3D shape; frontal 2D ratios
from its orthographic frontal projection):
| input | profile/3D angles (deg, 7) | frontal ratios (47) | frontal angles (deg, 7) |
|---|---|---|---|
| 1 photo: MediaPipe 3D | 9.21 | 0.380 | 2.34 |
| 1 photo: BA single view | 8.84 | **0.326** | 2.43 |
| 2 photos (−20, +20) | **7.20** | 0.428 | 2.35 |
| 3 photos (−30, 0, +30) | 8.62 | 0.354 | 2.72 |
| 5 photos (−40…+40) | 8.77 | 0.368 | 2.82 |
| 13 photos | 9.16 | 0.345 | 2.70 |
| video, 8 frames | 8.42 | 0.282 | 2.82 |
| video, best frontal frame only | 7.29 | 0.289 | 2.34 |
Per measurement (mean |error|, deg; 1 photo MediaPipe 3D → 2 / 3 / 5 photos → video 8 frames):
facial convexity 3.7 → 0.2 / 2.2 / 1.0 → 3.2; nasofacial 8.2 → 1.8 / 3.5 / 3.3 → 2.6; nasomental 9.3 → 1.7 / 3.7 /
3.3 → 2.7 — consistently better. **Not improved or worse**: nasofrontal (15.3 → 11.9–15.7), nasolabial (16.0 →
9.9–14.7, but the single-view BA gives 5.5), mentolabial (6.8 → 8.5–10.2), soft-tissue gonial angle (5.2 →
12.8–15.8), E-line lip distances (1.0–1.3 mm → 1.1–4.2 mm). Frontal ratios do not improve over one good frontal
photo (0.326) unless the focal is known (3 views with true focal 0.276).

**Consequence (what is enabled):** the reconstruction offers to fusion only facial convexity, nasofacial and
nasomental angles (`MV3D_MEASUREMENTS`), only when the views span ≥ 30° of yaw and ≥ 80 % of the involved landmarks
are triangulated; their SD = posterior SD ⊕ the dev RMS error over all multi-view configurations (1.9°, 3.5°, 3.8°;
single-view MediaPipe depth: 3.7°, 8.4°, 9.7°); status `estimated`, reliability ≤ moderate. Frontal measurements
always come from the photos themselves. This is DEVELOPMENT evidence only (one scan, 4 identities); the validation
team should test it on the held-out split before it is trusted.

**Runtime** (container under load average ≈ 50 on 4 cores): BA 1 view 5–9 s (≈ 20 LM iterations), 2–5 views 6–10 s
(5–8 iterations), 13 views 16–22 s; the dense covariance inverse (1434²) and sparse LU factorisations dominate. In
the 5-photo pipeline run the reconstruct stage took 14.4 s. Unloaded machines should be several times faster
(not measured here).

**Synthetic check (unit test)**: projections of a known deformed canonical face (nose +4 mm, chin +3 mm, 4 %
narrower) with 0.4 px noise: 3 views recover the shape to < 0.8 mm median and < 0.6 mm depth error, with depth
error < 0.6× the single-view error; an unknown focal (start 1100 vs true 1500 px, 5 views) moves towards the truth.

## Limits
* MediaPipe landmarks are *semantic* points whose surface location slides with the viewpoint (lip contours, eyelids,
  face oval, nasion region); triangulating the same index across views mixes surface points — the main reason
  several derived profile angles do not improve with more views.
* Absolute scale is assumed (iris or average eye spacing); focal length is weakly identifiable at ≥ 0.8 m.
* GT is one head scan (closed eyes, neutral) with smooth deformations: not population accuracy.
* Expression changes between views violate the rigid-shape assumption (selected video frames are neutral).
* Runtime figures were measured with the container under heavy shared load (load average ≈ 50 on 4 cores).

## Files
`reconstruct/__init__.py` (build_reconstruction), `mesh.py`, `multiview.py`, `_tessellation.py`; dev-only
`_dev_eval.py`; tests `engine/tests/test_reconstruct.py`, `engine/tests/test_fusion_pipeline.py`.
