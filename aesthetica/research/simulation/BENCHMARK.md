# Appearance simulation - benchmark, quality decisions and limitations (Team 11)

Module: `engine/aesthetica/simulate/` (RPC `simulate {analysis_dir, input_id, kind, params}`).
Scripts: `bench_simulate.py` (metrics -> `results/bench.json`), `summarize_bench.py` (tables below),
`make_showcase.py` (grids in `showcase/`). Tests: `engine/tests/test_simulate.py` (31 tests).
Model provenance / registry proposal: `MODELS.md`.

**Data** - development material only: StyleGAN faces in `data/dev_faces/` (MIT-tagged, synthetic), four
text-to-image faces from `data/dev_faces/quality_sfhq_t2i/` used for failure cases only (numbers below, never in
showcase images: redistribution licence unverified), and validation-harness **dev** renders of the CC-BY 3.0 head
scan (`validation/renders/dev/base`, yaw 10-40 deg; Lee Perry-Smith / Infinite-Realities, attribution in
`validation/harness/assets/ATTRIBUTION.md`). No held-out validation data were used. Showcase grids use only the
StyleGAN faces and the renders.

**Host caveat** - timings come from a shared 4-core x86 container with load average 25-46 during the runs (other
teams' jobs); they are upper bounds. Apple M4: not measured; an idle M4 is expected to be several times faster
(estimate only).

## 1. What ships

| kind | shipped | verdict on dev images | main limitations |
|---|---|---|---|
| `hair_colour` | yes | natural for darkening and for nearby shades (red -> brown, brown -> copper/auburn, greys on mid-brown short hair, salt-and-pepper); acceptable but wig-like for very dark -> blonde/platinum (warning) | short/coily/sparse hair tints the scalp (warning); receding hairline skin can be tinted; hair of a second person touching the subject is recoloured if MediaPipe does not detect that face; MediaPipe hair accuracy is lower for some textures (model card: IoU 75.2 % Western Africa vs 86.9 % Southern Asia) |
| `glasses` / `sunglasses` | yes | convincing frames at 0-40 deg yaw (renders), correct perspective, nose occludes the far lens, far arm hidden, subtle shadow; 9 styles, 14 colours incl. tortoiseshell, 8 tints | no ear model (arm fades out near the ear), no refraction/lens power effects, drawn over existing glasses (warning), frame size relative to an average face (+-6 %) |
| `facial_hair` | light/heavy stubble, short beard (<= 8 mm), moustache, goatee, sideburns, clean-shaven for stubble | stubble and short beards plausible incl. dark skin and oblique views; moustache/goatee good | **full_beard / length > 8 mm not available** (flat, no volume); **beard removal not available** (LaMa fails, below); growth pattern is generic |
| `brows` | yes | fuller / filled / extended / arched / raised / thinner / tinted brows look natural | stroke direction model is generic; thinning is a compression warp, not hair removal |
| `makeup` | yes | lip tint, under-eye correction (concealer-like), brow tint - subtle and natural | teeth/inner lip excluded only via the landmark contour |
| `geometry_warp` | yes (educational) | smooth, artefact-free 2D warps, exact requested 2D change; always side-by-side and labelled "Educational visualisation - not a prediction of any treatment" | 2D only (no tissue/bone/lighting model); chin projection shown as chin height (frontal approximation) |
| `hairstyle` | experimental | volume/length silhouette warp of the person's own hair: artefact-free but subtle; often invisible on tight crops (hair touching the frame) | **new cuts, fringes, shorter or shaved styles are not available**; Stable Diffusion path designed only (untested, disabled) |
| `combo` | yes | several styling steps on the original in one labelled image | geometry warps cannot be combined |

## 2. Labelling and never-feed-back safeguards
* Every image carries a visible badge "SIMULATION" (configurable corner/scale, cannot be disabled) with the sub-line
  "Illustration only - not a photo of a real outcome" or, for warps, "Educational visualisation - not a prediction
  of any treatment"; compare images label the left half ORIGINAL.
* PNG text chunks: `Aesthetica-Simulation=true`, `Description` (simulated-image statement), `Aesthetica-Kind`,
  `Aesthetica-Parameters` (JSON), `Aesthetica-Source-SHA256`, `Aesthetica-Input-Id`, `Aesthetica-Educational`;
  JSON sidecar with the same plus notes, warnings, preservation statistics, creation time.
* Outputs go only to `<analysis_dir>/simulations/`. Tests hash `result.json`, `inputs/`, `artifacts/` before and
  after all simulations: unchanged. The original photo is only read.
* Simulated images are refused as sources and as analysis input (`aesthetica.io.load_image` calls
  `simulate.is_simulation`), also after re-encoding, resizing, screenshots and small crops: PNG metadata/folder,
  visible-badge template matching and a perceptual-hash registry (section 13; adversarial audit B-03).

## 3. Preservation of the original and of unaffected regions
`results/bench.json`, 18 dev images x 20 configurations = 326 runs (bald closed-eye renders skip hair/makeup).
* **Pixels outside the declared edit mask: 0 changed in all 326 runs** (bit-identical; enforced by construction
  and checked by `preservation.changed_pixels_outside_mask` in every result and in the tests).
* SSIM of the unaffected region (outside the dilated changed area, badge excluded): 1.0000 in every run.
* Re-detected landmarks that should not move (e.g. eyes/nose/mouth for hair colour; eyes/brows/nose for facial
  hair; eyes/mouth for nose warps), shift in % of inter-ocular distance, median over images of the per-image
  median: hair colour 0.53-0.69, glasses 0.91-1.41 (the frame occludes the eye region the detector also uses),
  facial hair 0.47-0.88, brows 0.39-0.43, makeup 0.79, warps 0.46-0.64, hairstyle 1.03.
  **Detector noise floor** for comparison (same image re-encoded as JPEG q92, TTA 1): median 0.11-0.28 % IOD
  (max 0.3-1.4 %) on StyleGAN faces, 0.44-0.49 % on braids / renders, and 2.4 % (max 22 %) on the dramatically lit
  dark-background image `sfhq_darkbg`, which also produced the only gross outlier (aviator sunglasses: the
  re-detection jumped to a different region, 425 % IOD). Shifts are therefore at or near the detector's own
  instability; no identity-embedding model is used (none licence-cleared), so identity is judged visually.
* Original photo, `result.json`, `inputs/` and `artifacts/` are byte-identical after all simulations (tests).

## 4. Repeatability
Same input + parameters -> byte-identical PNG (glasses, short beard, hair colour checked; tests check hair colour).
Procedural randomness is seeded from the source hash, kind and the `seed` parameter; no timestamp in the PNG.

## 5. Runtime and memory (this host: 4 shared x86 cores, load average 17-35 during the runs)
1024x1024 dev images, wall time per call incl. photo decode, cached-landmark load and (first call per photo)
MediaPipe segmentation; median / max over 13-18 images:

| kind | median s | max s | tracemalloc peak MB |
|---|---|---|---|
| hair_colour | 1.4-2.9 | 3.5 | 210-300 |
| glasses | 1.4-2.0 | 3.3 | 280-310 |
| facial_hair heavy stubble / short beard / moustache | 3.0 / 5.2 / 0.9 | 7.9 / 15.7 | 125-135 |
| facial_hair clean_shaven (stubble) | 1.1 | 1.5 | 80 |
| brows | 0.25-0.40 | 0.7 | 32 |
| makeup | 0.5 | 0.6 | 65 |
| geometry_warp | 0.3-0.4 | 0.9 | 42-47 |
| hairstyle (experimental) | 1.1 | 1.9 | 200 |

12-MP photo (4032x3024; preview rendered at the default `max_side` 2048, original untouched), separate process
per feature, peak RSS incl. the MediaPipe segmentation baseline (774 MB on its own): hair colour 9.7 s / 1.44 GB,
glasses 5.6 s / 1.13 GB, facial hair (short beard) 4.8 s / 0.88 GB; at `max_side` 2560: brows 2.1 s / 0.23 GB,
geometry warp 4.2 s / 0.23 GB, makeup 2.4 s / 0.26 GB. Raising `max_side` to 2560 raised hair colour to 1.95 GB,
hence the 2048 default. LaMa (optional): 37-46 s per 512x512 pass here, ~0.6 GB.
Expected on an idle M4 (not measured): well under the times above; all features are CPU-only numpy/OpenCV plus
MediaPipe (XNNPACK), no GPU needed.

## 6. Hair segmentation and colour - failure cases
`hair_matte` = max(multiclass hair, hair segmenter) with the beard zone gated, trimap + local colour-model
matting (OKLab), skin-vs-hair suppression and a light guided filter.

| image | case | matte area / face size^2 | colour confidence in the unknown band | outcome |
|---|---|---|---|---|
| tpdne_1 | long straight, fringe | 1.00 | 0.93 | good; fringe gaps keep skin |
| tpdne_144 | curly red | 0.90 | 0.94 | good for darker targets; light targets slightly flat |
| tpdne_6765 | tight curls + second person | 0.65 | 1.00 | curls matted well; **undetected 2nd person's hair is recoloured** |
| tpdne_55 | long black, busy foliage background | 0.96 | 1.00 | good; lightening black hair looks wig-like (warning) |
| tpdne_9508 | very short coily hair, dark skin | 0.11 | 1.00 | **scalp between coils is tinted** (warning "short or sparse hair") |
| tpdne_9619 | bald scalp, light side hair | 0.04 | 0.58 | only the side hair changes; warning "very little hair" |
| sfhq_braids | braids, dark skin, dark background | 0.84 | 0.92 | braids found; boundary softer where braids meet the dark background |
| sfhq_darkbg | dark hair on dark background | 1.14 | 0.79 | colour model unreliable -> falls back to segmentation probability; boundary approximate (over-large matte) |
| sfhq_coily_blue | dyed blue, coily, dark skin | 0.23 | 0.70 | dyed hair under-segmented (also noted by the quality team: the hair model misses some dyed hair) |

MediaPipe model card: hair segmentation mean IoU 81.5 %, lowest for the Western Africa subgroup (75.2 %) - consistent
with the weaker results on coily/very short hair above. Not fixed here: needs a better hair model (FaRL/SegFace
class parsers are research-licensed only).

## 7. Glasses - pose awareness and fit
Frames are posed with the analysis' PnP pose and focal length and anchored on the person's own back-projected
landmarks. Pose vs harness ground truth on the dev renders (closed-eye head scan, 50 mm, 0.8 m):

| render | GT yaw | analysis yaw | GT pitch | analysis pitch |
|---|---|---|---|---|
| r_yaw10 | 10 | 10.0 | 0 | -1.0 |
| r_yaw20 | 20 | 18.0 | 0 | -3.9 |
| r_yaw30 | 30 | 25.8 | 0 | -2.5 |
| r_yaw-30 | -30 | -25.7 | 0 | -1.1 |
| r_yaw40 | 40 | 33.5 | 0 | -2.4 |

Yaw is under-estimated at large angles (Core Engine README: -2.9 deg bias at 25-45 deg); because the frame is anchored
on the observed eye/nose landmarks, a few degrees of pose error only change the wrap/arm perspective slightly - the
lenses stay on the eyes (`showcase/glasses.jpg`, yaw 10-40). Occlusion: nose hides the far rim/lens at 30-40 deg,
the far arm disappears behind the head ellipsoid, arms fade near the ear and under segmented hair. Views beyond
50 deg yaw are refused for all kinds (`unsupported_view`).
Fit guidance (evidence class 4, optician convention): frame width vs 90 % of the silhouette width at landmarks
127/356 ("about right" within +-5 %), pupil position vs lens centres, frame top vs lower brow edge. Millimetres
assume an average face (63 mm between eye-fissure centres): the iris-based scale is not used (D-013).

## 8. Facial hair
* Shipped: light/heavy stubble, short beard (<= 8 mm), moustache, goatee, sideburns; colour from the subject's
  eyebrows (or `color_hex`), grey fraction, density, patchiness, cheek line, neckline. Lips, nose and eyes are
  bit-identical (tests). Far-side upper cheek/sideburn is dropped at > 12 deg yaw (it would otherwise appear next
  to the eye in 2D).
* **Not shipped - full beard (> 8 mm)**: strands render as a flat dark mass without volume or silhouette change.
* **Clean-shaven**: stubble-length hair -> local frequency-separation filter (closing removes hair dots, shaving
  shadow matched to surrounding skin, grain re-synthesised): reduces stubble visibly but leaves a slight grey cast
  on heavy stubble. Beards (hair segmenter mean > 0.25 in the beard zone) -> **not available**: LaMa (big-lama
  ONNX, 37-46 s here) on a full beard re-synthesised beard texture from the surrounding beard and cannot invent a
  chin/jawline; kept only behind `experimental_lama=true` (off by default; optional download).

## 9. Educational geometry warps
Bounded features (jaw width +-8 %, face width +-6 %, nose width +-10 %, lip fullness +-25 %, eye spacing +-6 %,
chin height +-10 % as the frontal stand-in for chin projection); out-of-bound requests are rejected (never
clamped). The displacement field is calibrated so the 2D distance between the defining landmarks changes by exactly
the requested amount (achieved = requested to 4 decimals in all runs); minimum Jacobian determinant 0.38-0.85 (no
fold-over); app `measurement_id` values map to features (e.g. `nasal_index` -> nose width, `facial_index` -> face
width with inverted sign).

**Cross-team finding (detector sensitivity).** Re-detecting landmarks on the warped images shows that MediaPipe
registers only part of a local shape change:

| feature (requested 2D change) | detector-registered change (tpdne_5 / tpdne_13 / tpdne_3) |
|---|---|
| face width +6 % | +6.8 / +6.3 / +4.2 % |
| eye spacing +6 % | +4.6 / +4.2 / +3.0 % |
| jaw width +8 % | +3.9 / +5.3 / +0.6 % |
| nose width +8 % | +1.8 / +1.2 / +6.9 % |
| chin height +8 % | -0.5 / -1.8 / -4.4 % |

An independent image-edge measurement of the alar width on tpdne_5 (+10 % warp) gave +14 %, i.e. the image really
changed while the landmarks moved +2 %. The face-mesh regressor is strongly prior-driven for nose width and chin
height. Implication for Measurement / Validation: nose-width and chin-height measurements may under-report real
individual differences; this warp tool can serve as a controlled-perturbation test (requested vs registered
change) for measurement sensitivity.

## 10. Hairstyle and generative options
Only volume (top/sides) and length silhouette warps of the subject's own hair are available (experimental): no
artefacts in 11/13 images, but the effect is subtle and invisible when the hair touches the frame; refused for
bald heads and for warps that would fold. New cuts, fringes and shorter/shaved looks require a generative model:
`simulate/sd_coreml.py` documents an SD-1.5 inpainting path via apple/ml-stable-diffusion Core ML on macOS
(OpenRAIL-M use restrictions surfaced as `OPENRAIL_NOTICE`), **untested and disabled by default**; calls return
"not available".

## 11. Integration notes for the app / coordinator
* Result: `{path (absolute), relative_path, label "Simulation", notes [...], warnings [...], kind, params (resolved),
  preservation {...}, compare_path?, fit_path?, fit {...} (glasses), info {...} (warps), educational, runtime_s}`.
  `kind="capabilities"` returns all kinds, parameter specs (types, ranges, choices) and optional-model status -
  the Style Lab can build its controls from it.
* Errors: invalid kind/params -> -32602 with `data.valid`; unavailable features -> -32002 (`ModelError`,
  `data.code` = `feature_not_realistic` | `optional_model_not_installed` | `feature_disabled`; message contains
  "not available"); bad/missing source -> -32001 (`simulation_as_source`, `unsupported_view`, `not_found`, ...).
* The Style Lab's `full_beard` choice and `clean_shaven` on bearded photos return "not available"; the geometry
  slider (+-10 %) exceeds the jaw (8 %), face width (6 %) and eye spacing (6 %) bounds - read bounds from
  `capabilities`. Extra kinds not yet in the app: `makeup`, `hairstyle` (experimental), `combo`, `sunglasses`.
* `io.load_image` already calls `simulate.is_simulation()` (robust check, section 13).
* Proposal to Team 15: registry entries in `MODELS.md`.

## 12. Files
`engine/aesthetica/simulate/{__init__,dispatch,params,errors,context,label,colour,raster,warp,hair_colour,glasses,
facial_hair,inpaint,brows,makeup,geometry_warp,hairstyle,sd_coreml,fingerprint}.py`, `engine/tests/test_simulate.py`,
`engine/REQUIREMENTS_simulate.txt`, `research/simulation/{BENCHMARK.md,MODELS.md,bench_simulate.py,
summarize_bench.py,make_showcase.py,bench_fingerprint.py,results/{bench,fingerprint}.json,showcase/*.jpg}`.

## 13. Recognising re-encoded / resized / screenshotted / cropped simulations (audit B-03)
`engine/aesthetica/simulate/fingerprint.py`; `is_simulation(path)` (called by `aesthetica.io.load_image`) = any of
(1) PNG metadata or `simulations/` folder, (2) visible badge, (3) perceptual-hash registry.
* **Badge**: normalised cross-correlation of the badge's top band (orange bar + "SIMULATION") rendered natively and
  3x-supersampled, in four overlapping corner zones, on a geometric ladder of badge sizes (7 px to short side / 8
  after normalising to a 512-px short side). Threshold 0.58: highest score on 1,279 real photos (London 1,122 incl.
  3/4 and profile, 3DSK 100, dev faces) was 0.485 (p99 0.44); labelled images after JPEG/resize/screenshot >= 0.67
  (synthetic test, label_scale 0.5-2.5, all four corners, JPEG q70 + 50 %: >= 0.64). Requires the badge to stay in
  the picture and its text to be >= ~7 px high.
* **Registry** (hashes only, `<analysis>/simulations/registry.json`, ~10 kB per image, deleted with the analysis;
  `<app-support>/simulation_index.json` lists analysis folders, pruned when they disappear): 64-bit DCT pHash of
  the frame and 26 sub-windows (85 %/70 % crops on a 3x3 grid, one-sided 88 %/78 % crops) + edit signature (63-bit
  DCT hash + 4x4 chroma code of the edited region) of the simulation AND the original. Match = a window within
  Hamming 10 and, after a coarse-to-fine alignment search, edit signature <= 0.15 from the simulation, < 0.5 x its
  distance to the original and 0.03 closer than the original. The original photo itself therefore never matches.
  Edits whose simulation/original signatures differ by < 0.08 (subtle makeup, brows, warps) are left to the badge.

Detection (`results/fingerprint.json`; 151 simulation images: 11 dev faces/renders x 10 configurations, 15 London
faces x 2, compare images):

| copy of a simulation | detected (any check) | badge | registry |
|---|---|---|---|
| PNG copy elsewhere (metadata kept) | 151/151 | 151 | 123 |
| JPEG q70 | **151/151** | 151 | 125 |
| resized 50 % (+ JPEG q85) | **151/151** | 151 | 124 |
| screenshot-like (shown at 80 % in window chrome, gamma, PNG->JPEG q90) | **151/151** | 151 | 120 |
| crop 5 % / 3 % sides (badge partly cut) | **55/151** | 0 | 55 |
| crop 10 % all sides | **56/151** | 0 | 56 |
| bottom 15 % cut (badge removed) | **47/151** | 0 | 47 |

Crops by kind (5 % / 10 % / badge band removed): glasses 33/37, 37/37, 31/37; hair colour 15/37, 13/37, 14/37;
facial hair 6/22, 4/22, 2/22; geometry warps 1/33, 2/33, 0/33; brows 0/11 and makeup 0/11 (too subtle to separate
from the original by hashes - only the badge protects them, so a crop that removes the badge defeats detection).
Crop numbers use the shipped registry thresholds re-evaluated on the same queries (the first full run used looser
thresholds, see the JSON note).

**False positives: 0** - registry and badge - on 1,359 real queries: all 1,122 London images, 100 3DSK, 57 dev faces
and the 26 originals of the simulated photos as-is and after JPEG q70, 50 % resize, screenshot and the three crops
(the hardest case: the original shares its global hash with its simulations). The looser thresholds of the first
run (edit distance <= 0.2, ratio 0.6) flagged 2/1,359 (a London face of identical framing and a 3DSK face) - hence
0.15/0.5. Cost: ~0.3 s per real photo (badge search dominates; up to ~2 s on a loaded host).
Limitations: heavy crops (> ~20 %), rotations, mirroring, strong filters and re-photographing a screen are not
covered; registries only know simulations made on this device; an invisible watermark would add crop robustness
but would modify pixels outside the edit (rejected: unaffected regions stay bit-identical).
