# Synthetic ground-truth harness (Team 16 - independent validation)

Renders a CC-BY 3.0 textured head scan (Lee Perry-Smith / Infinite-Realities, see `assets/ATTRIBUTION.md`) with
exactly known cameras, defines ground-truth (GT) landmarks on the mesh, generates deformed identities, applies 2D
degradations and writes datasets with manifests. Everything runs offline in the project venv + headless Chromium
(SwiftShader WebGL). Full validation design: `validation/VALIDATION_PLAN.md`.

## Modules (`validation/harness/`)
| file | what |
|---|---|
| `web/render.html`, `web/render_driver.cjs` | three.js r170 scene (alpha background, shadow-mapped key light, fill, ambient, hemisphere), identity vertex-buffer swap, float **position pass** for verification; long-lived Playwright driver speaking JSON lines |
| `render.py` | `Renderer` (Python API + CLI): serves `validation/` over a local http port, drives one browser session for many views, composites the background, writes `<name>.png`, `<name>_mask.png` (head silhouette) and the `<name>.json` sidecar; `--selftest` geometric verification |
| `geometry.py` | conventions, `ViewGeometry` (K, R, t, head transform from the exported three.js matrices), projection, exact ray casting (Moller-Trumbore with 2D binning), visibility |
| `colour.py` | blackbody colour temperature -> linear sRGB (camera WB fixed at 6504 K) |
| `mp_runner.py` | independent MediaPipe Face Landmarker runner (IMAGE mode) |
| `gt_landmarks.py` | GT landmark definition by back-projection, stability report, `gt_for_view()` |
| `identities.py` | documented smooth deformations (identities); writes `validation/out/identities/<id>.bin` |
| `degrade.py` | 2D degradations with GT bookkeeping |
| `dataset.py` | experiment-suite expansion, dataset generation, manifest, read API (`Dataset`, `Record`) |
| `evaluate.py` | scoring of engine outputs vs GT + acceptance test vs raw baseline |
| `landmark_sets.py` | region index sets, named landmarks, harness ratio definitions |
| `gt/` | small GT definition files (kept in git): `<id>_landmarks.npz`, `<id>_stability.json`, `dolly_reference.json`, `mirror_perm.npy`, `identities_build.json` |

Scripts: `validation/scripts/define_all_gt.py`, `check_visibility.py`, `baseline_mediapipe.py`.

## Conventions (also in `geometry.py`)
* Pixels: corner convention, (0,0) = top-left corner of the image, pixel (c,r) centre at (c+0.5, r+0.5) = MediaPipe
  normalised x*W, y*H. For OpenCV subtract 0.5 from cx, cy.
* Camera frame: OpenCV (x right, y down, z forward). World = three.js world in metres.
* Head frame (GT 3D): metres, origin at the head pivot (approx. head centre), x = subject's LEFT, y up, z towards the
  camera at zero pose. 1 model unit = 0.05 m (outer-canthal distance 88.0 mm, bizygomatic (234-454) 136 mm,
  nasion-menton 110 mm - plausible adult male values; absolute scale is approximate).
* Pose: yaw + = subject turns to their left (nose moves to image right); pitch + = chin down; roll + = counter-
  clockwise in the image; Euler YXZ. `sidecar.head.pose_rel_deg` is the head pose relative to the camera (includes
  camera orbit). Absolute pitch zero = the scan's native orientation (not Frankfort). The scan's symmetry plane is
  within ~0.1 deg (mesh mirror fit) to ~1 deg (MediaPipe landmark pairs) of yaw zero.
* `dist` = camera centre to the frontal nose-tip plane (z = 0.0945 m in the head frame). Sidecars also give the
  exact camera-to-nose-tip distance.

## Rendering
```bash
source .venv/bin/activate
python -m validation.harness.render --view '{"f35":26,"dist":0.35,"pitch":-5}' --outdir validation/renders/adhoc --name selfie
python -m validation.harness.render --views my_views.json --outdir validation/renders/adhoc   # list of specs with "name"
python -m validation.harness.render --selftest      # -> validation/results/render_selftest.json
```
View spec keys: `W,H, f35 | fpx | dolly:{target_px, ref_len_m, ref_depth_m}, dist, yaw, pitch, roll, cam_yaw,
cam_pitch, cam_roll, tx, ty, identity, light ([x,y,z] or {az,el}), key_I, key_K, amb_I, amb_K, fill_I, fill_dir,
fill_K, hemi_I, shadow, shadow_radius, bg, exif_f35, near_far` (details in `render.py` docstring).
`f35` uses the 43.27 mm diagonal. **Dolly mode** sets f so that the outer-canthal distance (88.0 mm, at 42.4 mm
behind the nose-tip plane; `gt/dolly_reference.json`) is imaged at `target_px` at every distance.
Throughput: ~0.3-0.5 s per 960x1280 render (one browser session).

Sidecar (`<name>.json`): `intrinsics` (K, fx, fy, cx, cy, f35_effective, fov), `extrinsics` (R,t world->camera,
camera centre), `head` (mesh->world, head-frame->world, R/t head->camera, relative pose), `distances`, raw three.js
`projectionMatrix`, `matrixWorldInverse`, `headMatrixWorld`, `pivotMatrixWorld` (column-major), lighting, view spec.

### Geometric verification (`--selftest`, results/render_selftest.json)
Five views (frontal 50 mm, 26 mm selfie with off-centre camera, yaw35/pitch10/roll8, orbiting rolled camera,
50 m near-orthographic). (1) Position pass: the mesh-local surface point rasterised at a pixel centre, re-projected
with the exported matrices, lands on that pixel centre within <= 0.042 px (max over 2005 checked pixels);
vertex projections land within the expected half-pixel-diagonal (max 0.707 px) of the pixel showing the same
surface. (2) Nose-tip vertex: rendered surface at its projected pixel is 0.28 mm from the vertex (pixel footprint
0.54 mm). (3) Silhouette of the mesh rasterised in Python with the exported matrices vs WebGL alpha mask:
IoU >= 0.9988, mean boundary offset <= 0.08 px. (4) K/R/t pinhole projection == raw three.js matrix projection
(< 1e-6 px). JS and Python vertex arrays are bit-identical (checksum).

## Ground-truth landmarks (`gt_landmarks.py`)
24 canonical near-orthographic frontal renders per identity (30-100 m, dolly face size 240-360 px IOD-equivalent,
+-1 deg pose, framing shifts, light jitter) -> MediaPipe -> ray cast of each landmark pixel onto the mesh ->
per-landmark medoid of the 24 surface points (front-most depth cluster for depth-ambiguous landmarks).
Stored as triangle id + barycentric coordinates (+ head-frame 3D). Base identity: median 3D scatter 0.57 mm over
all 478, stable core (367 landmarks) median 0.51 mm / p90 0.90 mm; 2D scatter in the reference view 1.1 px
(0.37 % of IOD). Flags: `depth_ambiguous` (inner-lip seam, jaw contour: rays graze into the mouth slit or past the
jaw), `silhouette` (|cos| < 0.3 to the frontal view), `stable_core` (used for error statistics).
For any render, GT 2D = exact projection; visibility = exact ray cast + facing test, with a 3-level `vis_class`
(2 clear / 1 ambiguous: grazing or <3 mm micro-occlusion, e.g. closed-eyelid crevices / 0 hidden). Cross-check
with the WebGL depth buffer: 94-99 % agreement overall, 98.4-100 % on clear classes
(results/visibility_crosscheck.json).

**Caveats.** (1) GT = MediaPipe's own frontal semantics transported in 3D: tests consistency/robustness, not
anatomical truth. (2) Eyes are CLOSED in the scan: eyelid/iris landmarks, eye opening, iris diameter and
iris-based distance estimation cannot be validated (eyes+iris are excluded from the stable core). (3) Contour
(face-oval) landmarks are view-dependent occluding-contour points in MediaPipe; the GT keeps a fixed surface point,
so contour errors under pose/perspective partly reflect this definitional difference - they are reported
separately. (4) One scan (adult male, closed mouth, bald, neutral expression); identities are deformations of it
with the same texture: no skin-tone, age, sex, hair, beard or expression variation. (5) Head and bust rotate
rigidly about the pivot (no neck articulation). (6) Rendering is rasterised PBR with shadow maps (no subsurface
scattering, no global illumination, no lens distortion/vignetting/rolling shutter, no depth of field).

## Identities (`identities.py`, spec `validation/experiments/identities.yaml`)
Smooth (C1) anatomically anchored displacement fields: face_width, jaw_width, midface_length, lower_face_length,
forehead_height, nose_projection, chin_projection. 8 deformed identities, max displacement 3-7 mm, edge strain
p1-p99 within -10 %..+18 %. Preview: `validation/results/identities_preview.jpg`. GT per identity: canonical
MediaPipe re-definition (primary; `uv`) and barycentric transport of the base GT (`uv_transported`); they differ
by a median 0.16-0.49 mm on the stable core (results/gt_definition_summary.json).

## Degradations (`degrade.py`)
resize (face_px target / upsample-back), jpeg, webp, gaussian/motion/defocus blur, signal-dependent noise,
exposure, gamma, contrast, white balance, crops (chin/forehead/side/tight/centre), hair cap with fringe, hand-like
occluder, glasses/sunglasses overlay, background replacement, screenshot (UI bars), recompression chains,
horizontal mirror (with MediaPipe left/right index permutation `gt/mirror_perm.npy`, an involution derived from
MediaPipe on flipped canonical renders; 19/19 known pairs). GT landmarks are transformed with every geometric op;
synthetic occluders give `occluded_2d`.

## Datasets (`dataset.py`)
```bash
python -m validation.harness.dataset generate --split dev        # ~3-4 min
AESTHETICA_VALIDATION_TEAM=1 python -m validation.harness.dataset generate --split heldout
python -m validation.harness.dataset stats --split dev
```
Clean renders: `validation/renders/<split>/<identity>/<hash>.{png,json,_mask.png,gt.npz}`; degraded items and
manifests: `validation/out/datasets/<split>/` (`manifest.jsonl`, one record per item with params, view spec, ops,
relative pose, distances, effective K of the delivered image, claimed EXIF focal, paths). GT npz per item:
`uv`, `visible`, `vis_class`, `in_frame`, `occluded_2d`, `facing_cos`, `depth_m`, `p_cam_m`, `p_head_m`,
`stable_core`, `scale_px` (frontal-equivalent outer-canthal px), `uv_transported` (deformed ids), `index_perm`.

## For engine teams (DEVELOPMENT split only)
```python
from validation.harness.dataset import Dataset
ds = Dataset("dev")
for rec in ds.records(experiment="yaw_sweep"):
    rgb, gt, K = rec.image(), rec.gt(), rec.K
```
Score your outputs: write a JSONL of `{"item_id", "landmarks", "pose", "frontal_landmarks", "ratios", "ratio_ci95"}`
and run `python -m validation.harness.evaluate --split dev --pred preds.jsonl --baseline`. Do not open or tune on
`heldout` (the read API refuses it without `AESTHETICA_VALIDATION_TEAM=1`).

## Engine validation (system under test)
`validation/scripts/engine_run_heldout.py` (engine on the held-out split: detect TTA 8, pose with/without EXIF-equivalent
focal, normalize_face, registry measurements), `london_eval.py` (real faces: Face Research Lab London set; manual-template
landmark accuracy, cross-pose/expression consistency, iris scale), `engine_analyze.py` + `engine_report.py` ->
`validation/results/engine_validation_v1.{md,json}` (verdicts ENABLE / LIMIT / DISABLE). Real-face images and overlays
stay in `validation/out/london/` (never in `results/`; the repository is public).

## Validation v2 (2026-12-02)
Fresh held-out split `heldout_v2` (`experiments/fresh_v2.yaml`: 200 random views of id04-id08, generated after the
engine was calibrated on v1 held-out statistics). Scripts: `scripts/v2_make_jobs.py` (job lists, EXIF-equivalent copies
via lossless PNG eXIf / spliced JPEG APP1), `v2_pipeline_batch.py` (full `pipeline.analyze`, compact summaries),
`v2_component_run.py`, `v2_iris_scale.py`, `v2_gain_london_warps.py` (known 2D warps of real faces),
`v2_gain_synthetic.py`, `v2_guidance_fusion.py` (retake-guidance loop, multi-photo fusion), `v2_analyze.py`,
`v2_report.py` -> `results/engine_validation_v2.{md,json}`. Real-face derived images: `out/v2/` only.

## Validation v3 (2026-12-02, final round)
Fresh split `heldout_v3` (`experiments/fresh_v3.yaml`: random views, mixed-quality fusion pool, shared close-range sets).
Scripts `scripts/v3_*.py` (jobs, same-subject FAR/FRR on pairs outside the engine's calibration incl. 3DSK identities,
recompute/attenuation-flag checks, guidance regression) -> `results/engine_validation_v3.{md,json}`.
