# Models used by Aesthetica

Source of truth: `registry/models.yaml`. That file has 37 entries: runtime models, optional models, and models that
were evaluated and rejected. Licence statements there were read from primary sources on 2026-12-02. Accuracy
figures marked "reported" come from the model authors' cards and were not reproduced by the project unless stated.
Project measurements are named with their source file.

To regenerate the raw data behind the tables below:

```bash
.venv/bin/python - <<'EOF'
import yaml
for m in yaml.safe_load(open("registry/models.yaml"))["models"]:
    print(m["id"], m.get("file_name"), m.get("file_size"), m.get("sha256"), m.get("license_weights"), sep=" | ")
EOF
```

## How model integrity is guaranteed

* **Installer.** `scripts/install_engine.sh` downloads every registry entry that has a `file_name`, a download URL
  and a `sha256` into `~/Library/Application Support/Aesthetica/engine/models/`. It verifies each file's SHA-256 and
  deletes it on mismatch. Entries without a hash are refused unless `--allow-unverified` is given. The results go
  to `engine/models/models_status.json`.
* **Self-test.** `python -m aesthetica selftest` re-hashes every installed file listed in the registry and fails on
  a mismatch.
* **SigLIP pin in code.** `engine/aesthetica/aesthetics/appearance.py` contains the SigLIP hash and refuses to load a
  file that differs. The fitted coefficients in `registry/aesthetic_model_params.json` are valid **only** for that
  exact file.
* **Result provenance.** Each `result.json` records, under `provenance.models`, the SHA-256 of the face landmarker,
  the SigLIP model (when installed) and both segmentation models actually used (`pipeline.provenance()`).
* **No network at runtime.** The MediaPipe Tasks library sends usage logs to `play.googleapis.com` whenever a
  landmarker or segmenter is created (found by the adversarial audit, A-11). The engine routes all such traffic to a
  closed local port, and on macOS the app runs the engine in a deny-network sandbox (D-019,
  [PRIVACY.md](PRIVACY.md#2-what-never-leaves-the-mac-and-how-that-is-ensured)). Check any new native library for
  the same behaviour.

---

## 1. Runtime models (downloaded and verified by the installer)

Total download: 392,961,647 bytes (≈ 393 MB).

| id | File (under `engine/models/`) | Size (bytes) | SHA-256 | Licence | Used for |
|---|---|---|---|---|---|
| `siglip_b16_vision_onnx` | `aesthetics/siglip_b16_vision.onnx` | 371,819,850 | `f89d41bac7f4d4b87e010a467d93f98689d708916ed22f5a07f96fdfa26f475f` | Apache-2.0 (weights: google/siglip-base-patch16-224; ONNX export by Xenova); onnxruntime MIT | Appearance embedding for the overall estimate |
| `mediapipe_face_landmarker` | `mediapipe/face_landmarker.task` | 3,758,596 | `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff` | Apache-2.0 | Face detection, 478 landmarks, 52 blendshapes, transform |
| `mediapipe_selfie_multiclass_256` | `mediapipe/selfie_multiclass_256x256.tflite` | 16,371,837 | `c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0` | Apache-2.0 | Hair / face skin / body skin / clothes / background / other masks |
| `mediapipe_hair_segmenter` | `mediapipe/hair_segmenter.tflite` | 781,618 | `2628cf3ce5f695f604cbea2841e00befcaa3624bf80caf3664bef2656d59bf84` | Apache-2.0 | Second hair mask (agreement check for hair occlusion) |
| `mediapipe_blazeface_short_range` | `mediapipe/blaze_face_short_range.tflite` | 229,746 | `b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f` | Apache-2.0 | Downloaded and verified, but **not loaded by the engine code**. It is byte-identical to the detector inside `face_landmarker.task`. |

The registry has one more runtime entry, `mediapipe_canonical_face_geometry`
(`geometry_pipeline_metadata_landmarks.binarypb`, 19,376 bytes, SHA-256
`bdbcda96dfcb7da883da124aaa2c55dee49770d934f0fcc71747f8c21bdc75b4`). It is a member *inside*
`face_landmarker.task` and is not downloaded separately; the self-test lists it as "not installed" (PASS).

### 1.1 SigLIP B/16 vision tower (`siglip_b16_vision_onnx`)

* **Purpose.** Computes a 768-number image embedding of a landmark-aligned face crop: 224 px, "loose" crop
  including hair, averaged with its mirror image. Before embedding, the crop is **exposure-normalised**
  (`expnorm_v1`: one gain in linear light so that the median skin luminance is 0.40), so brightness does not move
  the score. A ridge regression fitted on the London and 3DSK panel means turns it into the overall estimate
  (`docs/METHODOLOGY.md` §5.8, §6, decision D-017). The same in-memory embedding drives the same-subject check
  among one analysis's inputs (D-020). The embedding is **never written to disk**.
* **Source.** `https://huggingface.co/Xenova/siglip-base-patch16-224/resolve/main/onnx/vision_model.onnx`
  (docs: `https://huggingface.co/google/siglip-base-patch16-224`). Version: SigLIP base patch16 224, vision tower,
  fp32 ONNX (Xenova export).
* **Hardware.** CPU through onnxruntime (macOS arm64 wheels exist). On macOS the engine can use Core ML instead,
  but only after a calibration on that Mac shows identical results and a speed gain (`engine/aesthetica/perf.py`).
  Timings: [PERFORMANCE.md](PERFORMANCE.md) (**TODO(final numbers): performance**).
* **Project benchmark** (held-out cross-validation on 200 reference faces, METHODOLOGY §0, §5.8, §6), for the
  shipped exposure-normalised model: r = 0.66 [0.58, 0.73] with the panel mean (female 0.74, male 0.57), MAE 0.59
  points, 80 % interval coverage 0.80. Cross-panel transfer r = 0.59 / 0.60. Same-person stability: r = 0.91
  between neutral and smiling photos (RMS shift 0.28). Darkening a photo to 0.15× exposure shifts the score by
  +0.02 (plain crop: +0.38).
* **Limitations.** A generic web-trained embedding. It encodes photographic style as well as the face, which is
  why a level shift between photo domains (−0.46 / −0.66 points between the two panels) is added to the intervals
  (`photo_domain` SD 0.57). The demographic balance of its training data is unknown. Project fairness audit: no
  detectable residual bias by panel, sex, age band, ethnicity label, skin colour or skin-luminance tertile;
  inconclusive for groups of at most 13 faces.
* **Replacing it** invalidates `registry/aesthetic_model_params.json` *and* the same-subject thresholds in
  `engine/aesthetica/fusion/identity_calibration.json` (which record the model hash and pre-processing; a test fails
  on mismatch).
* **If missing.** If the file or onnxruntime is missing, or the hash differs, the engine falls back to the
  geometry-only model (female r = 0.41; male r = 0.25, so **male scores are withheld**).

### 1.2 MediaPipe Face Landmarker (`mediapipe_face_landmarker`)

* **Purpose.** The primary landmark model (decision D-003). It detects faces and returns 478 3D landmarks (468 mesh
  vertices plus 10 iris points), 52 ARKit-style blendshape coefficients and a facial transformation matrix. The
  engine re-solves head pose with its own camera model; it does not use MediaPipe's 63° virtual-camera pose.
* **Source.** `https://huggingface.co/litert-community/MediaPipe-FaceLandmarker/resolve/main/face_landmarker.task`;
  alternative: Google Cloud Storage `…/face_landmarker/float16/latest/face_landmarker.task` (byte-identical).
  Version: float16 bundle, GCS generation 1683136941468629 (2023-05-03). Model cards: Face Mesh V2 (2022-09-15),
  Blendshape V2 (2022-11-11). Local copies of the cards: `models/mediapipe/model_cards/`.
* **Bundle members (SHA-256):** `face_detector.tflite` b4578f35…, `face_landmarks_detector.tflite` c7d54204…,
  `face_blendshapes.tflite` 4f36dded…, `geometry_pipeline_metadata_landmarks.binarypb` bdbcda96….
* **Reported accuracy.** 2D error normalised by the inter-ocular distance (IOD), on 1,700 smartphone selfies:
  2.62 % (tracking) / 3.24 % (first frame); human inter-annotator 2.56 %. Blendshape mean absolute deviation 0.199.
  Demographic evaluation by region, perceived gender and Fitzpatrick type (2.49–2.90 %); no age evaluation.
* **Project measurements.**
  * Synthetic held-out renders (`validation/results/engine_validation_v1.md` §1–2): detection 99.7 % with the
    engine's tiled small-face search (single-pass MediaPipe: 90.4 %). Median core error 1.49 % of the outer-canthal
    distance with 8 TTA passes vs 1.56 % single pass.
  * Real faces vs manual templates (London set, 102 faces, §7a): eye and mouth points 0.9–1.8 % of the
    inter-pupillary distance (median); subnasale 2.8 %; menton 3.8 %. The iris diameter is **6.2 % larger** than the
    manually annotated iris (204 eyes). The engine therefore divides it by 1.06, but absolute scale stays disabled
    (D-013).
  * TTA landmark spreads under-state the real error (about 3.6× on renders, 4.5× on real faces). The engine inflates
    them per region (D-009).
* **Limitations.** Designed for AR/selfie video. Depth (z) is not metric. Anatomical points such as gonion and
  menton are statistical approximations. According to the card it is unsuitable beyond 80° of turn, 8° of roll
  in the crop, or less than 50 % of the face visible. In practice the face is lost beyond about 60–70° of yaw, so
  true profiles use the separate silhouette-based profile module. Out of scope per the card: surveillance and
  identity recognition.

### 1.3 MediaPipe Selfie Multiclass 256×256 (`mediapipe_selfie_multiclass_256`)

* **Purpose.** Per-pixel classes: background, hair, body skin, face skin, clothes, other (accessories). The engine
  runs it three times per image (whole image, a 3.5× and a 2.2× face-size crop) and blends the results
  (`engine/aesthetica/quality/README.md` §2).
* **Source.** litert-community on Hugging Face (alternative: GCS float32). Version: float32, GCS generation
  1682480017063560.
* **Reported accuracy.** Mean IoU 77.23 % (SD 11.14) on 918 images. Monk skin tones 9–10: 68.25 % vs 79.18 % for
  tone 6. **The darkest skin tones are measurably worse.**
* **Project observations** (development checks, not a validation): it labels beards as face skin, shows a faint
  "face skin" ghost on uniform grey backgrounds, and gives coarse boundaries at the hairline and beard edges.
  Timings: [PERFORMANCE.md](PERFORMANCE.md).

### 1.4 MediaPipe Hair Segmenter (`mediapipe_hair_segmenter`)

* **Purpose.** Binary hair mask at 512×512, run on a 2.6× face-size crop. It is used together with the multiclass
  hair class: hair over a region is a "reliable detection" only when both models agree, otherwise "suspected".
* **Reported accuracy.** Mean IoU 81.5 % (SD 16.3 %) on 1,445 selfies; by region 75.2 % (Western Africa) to 86.9 %
  (Southern Asia). Textured and coily hair score lowest. Mohawks and long braids may not be segmented.
* **Project observations.** It labels beards as hair, misses some dyed (blue) hair and short dark beards on dark
  skin, fires on fur collars, and partly marked the bald validation head as hair.

### 1.5 BlazeFace short-range (`mediapipe_blazeface_short_range`)

Reported recall 99.1 % (17 subregions), precision 95.1 %; operating envelope faces within ~2 m, ≥ 20 % of the image.
It is kept in the registry and verified by the installer, but the engine never loads it: the same detector runs
inside the landmarker bundle.

---

## 2. Models embedded in the code or registry (no download)

| Item | Where | Licence | Use |
|---|---|---|---|
| MediaPipe canonical face mesh (`canonical_face_model.obj`, 468 vertices, 898 triangles) | `engine/aesthetica/detect/_canonical_mesh.py`, `engine/aesthetica/measure/data/mediapipe_canonical_face_468.npy`, `research/photography/derivations/canonical_face_model.obj` | Apache-2.0 | Left/right symmetry permutation, pose fitting shape, mesh topology. Never used as an "average face" reference. |
| Face-mesh tessellation (852 triangles) | `engine/aesthetica/reconstruct/_tessellation.py`; Swift copy in `app/Sources/AestheticaCore/Topology/FaceMeshTopology.swift` | Apache-2.0 (MediaPipe) | 3D mesh export and display |
| Fitted aesthetic model | `registry/aesthetic_model_params.json` (made by `research/methodology/fit_final.py`) | Project file; aggregate statistics only | Reference shapes, ridge coefficients, residual SDs, reference distributions |
| Self-test face | `engine/aesthetica/detect/_selftest_image.py` (StyleGAN2 image, MIT-tagged dataset) | MIT tag (uploader's declaration) | `python -m aesthetica selftest` |

## 3. System models used by the app

| Model | Use | Notes |
|---|---|---|
| Apple Vision `VNDetectFaceRectanglesRequest` (revision 3), `VNDetectFaceLandmarksRequest`, `VNDetectFaceCaptureQualityRequest` | Live guidance in **Capture** (yaw/pitch/roll, pupils, capture quality) at ~15 fps | Part of macOS; no file to download. Accuracy not published by Apple. The pitch sign is not yet verified on real hardware (`app/BUILD_STATUS.md`). Never used for measurements. |

## 4. Optional models (not installed by the installer)

| Model | Status | How to get it | Notes |
|---|---|---|---|
| LaMa inpainting, `lama_fp32.onnx` (big-LaMa exported to ONNX), 208,044,816 bytes, SHA-256 `1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6` | Optional, off by default | Download from `https://huggingface.co/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx` and place it at `engine/models/optional/lama/lama_fp32.onnx`, or point `AESTHETICA_LAMA` at it. The engine checks this hash before use. `AESTHETICA_DISABLE_LAMA=1` turns it off. | Used **only** by the facial-hair simulation "clean shaven" with `experimental_lama: true`. It **fails** the realism benchmark on full beards (`research/simulation/BENCHMARK.md`). Code licence Apache-2.0, but the weights were trained on Places2, whose terms are research-oriented, and the ONNX file is a third-party re-host. Acceptable only under the personal, non-commercial scope (D-010; review_wave1 F-13). |
| Stable Diffusion 1.5 inpainting via Core ML (`engine/aesthetica/simulate/sd_coreml.py`) | Designed only, **untested**, disabled | Needs macOS on Apple Silicon, the Core ML resources and `AESTHETICA_ENABLE_SD=1` | CreativeML OpenRAIL-M use restrictions apply (no medical advice, no non-consensual depiction of real people). The engine's capability report carries this notice. Not part of any shipped feature. |
| DINOv2-small ONNX (`dinov2_small.onnx`, SHA-256 `83141175ec78b4ff9a2bb58a4c7c264ba0054d1c2e122e5a8114b79a8d4179ea`) | Research only | Development cache `data/derived/models/` | Evaluated alternative embedding (r = 0.56, poor cross-panel transfer). Not used at runtime. |

The `lama_big` entry in `registry/models.yaml` agrees with this: `recommended: false`, `required: false`, and its
notes call it an optional download, off by default, with Places2-trained weights whose terms are research-oriented
(review_wave1 F-13). It has no `file_name` or `sha256`, so the installer never downloads it; the engine checks the
hash above before using a file you supply.

## 5. Evaluated and not used

All of these are documentation-only entries in `registry/models.yaml` (no file is installed). The main reasons
are licences that conflict with the project's rules (decision D-008: permissive licences only for shipped models),
required registration, or no measurable benefit.

| id | What it is | Verdict |
|---|---|---|
| `apple_vision_face_landmarks` | Apple Vision landmarks and pose | Used only for live capture guidance (section 3) |
| `dlib_shape_predictor_68` | 68-point landmarks | Weights non-commercial (300-W); superseded |
| `face_alignment_fan` | FAN 2D/3D landmarks | Validation cross-check only; dataset-inherited terms |
| `spiga` | Landmarks + head pose | Non-commercial research weights; possible offline validation reference |
| `pipnet` | Fast landmarks | Non-commercial research weights |
| `hrnet_facial_landmarks` | HRNetV2 landmarks | Licence unknown; blocked |
| `insightface_2d106_3d68` | InsightFace landmarks | Non-commercial; ships identity recognition; avoided |
| `3ddfa_v2` | 3DMM regression | Basel Face Model terms; offline pose cross-check at most |
| `openface_2`, `openface_3` | Landmarks, AUs, gaze | Non-commercial research |
| `farl_facer_lapa_parser` | Fine-grained face parsing | Dataset terms; optional offline validation only |
| `bisenet_face_parsing_celebamaskhq`, `segformer_face_parsing_jonathandinu`, `segface` | Face parsing (CelebAMask-HQ family) | Non-commercial research/education only |
| `flame_family_deca_emoca_mica_smirk` | FLAME-based 3D reconstruction | Requires FLAME registration; blocked |
| `deep3dfacerecon_pytorch` | BFM-based 3D reconstruction | Requires Basel Face Model registration; blocked |
| `dinov2_small` | Image embeddings | Evaluated (section 4); SigLIP selected |
| `siglip_base_patch16_224` | Full SigLIP (image + text) | The vision tower is used (section 1.1); the text side is not |
| `openai_clip` | Image-text embeddings | Model card puts deployed use out of scope |
| `apple_mobileclip_dfn` | Image-text embeddings | Research licence not reviewed in full |
| `opencv_brisque`, `pyiqa_toolbox` | Generic image-quality metrics | Not used; explicit face-specific detectors instead (`quality/`) |
| `mivolo_v2`, `vit_age_classifier_fairface` | Age/gender estimation | Not used: no age or sex estimation by design (D-014); licences non-commercial or missing |
| `sd15_inpainting`, `sdxl_inpainting_0_1`, `controlnet_sd15`, `apple_ml_stable_diffusion` | Diffusion editing | Only the SD 1.5 Core ML design exists, disabled (section 4) |
| `flux1_dev_family` | FLUX.1 [dev] editing | Licence bans biometric processing; blocked |
| `hairclip` | StyleGAN hairstyle editing | Non-commercial dependencies; poor identity fidelity |

## 6. Changing a model

The procedure is in [MAINTENANCE.md → Adding or replacing a model](MAINTENANCE.md#8-adding-or-replacing-a-model).
In short: add or update the registry entry with an exact `file_name`, URL, `file_size` and SHA-256 of a file you
downloaded and hashed yourself, run the installer and the self-test, then re-run the validation (and, for the
appearance model, re-fit the methodology) before you trust any output.
