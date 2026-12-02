# Team 15 – Data, Models & Licensing: Report (2026-12-02)

Saved by the coordinator from Team 15's hand-back (the subagent could not write this file itself).
Registries: `registry/datasets.yaml`, `registry/models.yaml`. Governance: `GOVERNANCE.md`. Sources: `sources.json` (87). Scripts: `scripts/` (run `.venv/bin/python -I <script> <data path>`). Licence quotes were read from primary sources on 2026-12-02. "Computed here" = produced by T15 from downloaded files; other numbers are as reported by the authors.

## 0. Executive summary

**Usable calibration datasets (downloaded and verified):**

| Dataset | Subjects | Ages | Raters | Licence |
|---|---|---|---|---|
| Face Research Lab London Set | 102 (49 F/53 M), 10 views each | 18–54 (2 missing) | 2,513, full matrix, 1–7 | CC BY 4.0, signed consent |
| 3DSK face set (OSF a3947) | 100 (50/50), frontal | 18–33 | 200 per sex, 1–7 | CC BY 4.0 (declared) |
| CFD 3.0.1 norms only (no images) | 827 | MR/INDIA self-reported 18–50; CFD main set has no self-reported age (site: 17–65) | mean/SD per face only | CFD terms: non-commercial scientific research, no redistribution or publication |

The large facial-beauty benchmarks (SCUT-FBP5500, MEBeauty, etc.) fail the no-minors rule or the access rules. None were downloaded.

**Rater variability (computed here), share of single-rating variance:**
- London Set: face 24%, rater leniency 28%, rater×face interaction plus noise 48%. ICC(3,1) 0.34; ICC(2,k) 0.999.
- 3DSK: ICC(3,1) 0.27–0.29.

Any score is a population average that individuals often disagree with; the UI must show this.

**Recommended stack:**

| Purpose | Ship | Cross-check / dev only | Avoid |
|---|---|---|---|
| Landmarks + pose | MediaPipe Face Landmarker (Apache-2.0) | Apple Vision (76 pts, yaw/pitch/roll, faceCaptureQuality); SPIGA/PIPNet offline | dlib-68 (300-W non-commercial), InsightFace (non-commercial + recognition), OpenFace 2/3 (CMU non-commercial), HRNet (no licence) |
| Segmentation | MediaPipe multiclass + hair; brow/lip/eye regions from mesh polygons | FaRL/facer LaPa parser (LaPa allows "personal experimentation") | CelebAMask-HQ parsers (non-commercial research/education) |
| 3D | MediaPipe transform matrix + canonical model | 3DDFA_V2 (BFM academic-only) | DECA/EMOCA/MICA (MPI non-commercial, FLAME registration), Deep3DFaceRecon (BFM registration) |
| Embeddings | DINOv2-small, SigLIP (Apache-2.0) | open_clip (MIT) | OpenAI CLIP (model card: "Any deployed use case … is currently out of scope") |
| Image quality | Face-region checks + OpenCV BRISQUE + Apple faceCaptureQuality | pyiqa (PolyForm non-commercial; personal use allowed) | – |
| Age | Not needed; rely on 18+ self-attestation | MiVOLO v2 (CC BY-NC) as a soft warning only | Apparent-age model as an 18+ gate |
| Simulation | LaMa; SD 1.5 inpainting + ControlNet via apple/ml-stable-diffusion | SDXL inpainting (OpenRAIL++) | FLUX.1 dev/Fill/Kontext ("biometric processing" banned); HairCLIP |

## A. Datasets

### A.1 Downloaded
**London Set** (figshare doi:10.6084/m9.figshare.5047666.v5, CC BY 4.0)
- Consent, verbatim: "All individuals gave signed consent for their images to be 'used in lab-based and web-based studies in their original or altered forms and to illustrate research…'"
- Verified: 13 files match MD5; 1,020 JPEGs at 1350², all decode; 102 template files with 189 landmark points (neutral front); ratings 2,513 × 102, values 1–7, no gaps.
- Ages 18–54, median 25.5; ids 031 and 135 have no age (exclude in strict mode).
- Ethnicity (dataset labels): white 69, black 13, west_asian 10, east_asian 9, mixed 1.
- Raters: 1,552 F / 955 M; ages 17–88; 189 are 17 — dropping them changes variance shares by < 0.01.
- Uses: calibration, rater-variability modelling, pose robustness (5 poses), independent manual landmarks.

**3DSK** (OSF a3947, CC BY 4.0)
- All 10 files match SHA-256/MD5; 100 JPEGs at 1350×1800 (W×H, portrait) with 189-point templates; ages 18–33.
- Ratings: 200 raters × 50 faces per sex, 1–7, complete; split-half reliability 0.988.
- Provenance caveat: photos appear to come from 3d.sk; consent isn't documented. Keep local; do not redistribute.

**CFD norms (no images)**
- Taken from the direct "norming data & codebook only" link. Terms of use: (1) non-commercial scientific research only; (2) no publication without written consent; (3) no redistribution, including to cloud AI image services; (4) no identification attempts; (5) acknowledge in published work. **User to confirm these terms fit, or delete `data/chicago_face_database_norms/`.**
- CFD main set: 597 models; self-reported age empty for all; rater-estimated age 16.9–56.4, 3 rated under 18. CFD-MR: self-reported 18–45 (9 missing). CFD-INDIA: 18–50 (1 missing). Raters per face 13–131. Scale 1–7.
- Exploratory (computed here; adults with self-reported age ≥18, n=220; Spearman; 22 uncorrected tests): women EyeSize ρ=+0.30 (p=0.002), LipFullness +0.19 (p=0.047); men nothing below p=0.05. Single ratios explain little.

### A.2 Not usable
| Dataset | Reason |
|---|---|
| SCUT-FBP5500 | Paper: subjects "aged from 15 to 60", no per-image ages; web images without consent; non-commercial research only |
| SCUT-FBP 500 | Ages unknown; Internet images; site returned 503 |
| MEBeauty | "diverse in age", no labels; no consent; non-commercial; HF copy gated |
| 10k US Adult Faces | Request form + licence; age only as rated bins including "<20" |
| CFD images | Request form needing university affiliation |
| Oslo FDB | Agreement form; page 404 |
| MPI FACES | Accounts granted case-by-case |
| HotOrNot (2010) | No official distribution; no consent |
| LiveBeauty (2025) | Not released |
| LSAFBD | No release found |
| CelebA "Attractive" | Binary label; non-commercial; no ages |
| OMI | Synthetic faces, CC BY-NC-SA; perceived-age slider only |

### A.3 Filtering unlabeled datasets by apparent age — not recommended
Apparent-age models err by several years, so 15–17-year-olds would pass an 18+ cut; a conservative cut skews the data. Unnecessary given London + 3DSK.

### A.4 How to use the data
- Fit sex-specific models on London (strict: 100 people) + 3DSK (100).
- Leave-one-subject-out validation with confidence intervals; with N≈200 use few, pre-registered features.
- Model each rater's score as a distribution (mixed model with rater effect), not only the mean.
- Use London's 5 poses to measure ratio drift with head turn and expression.

## B. Landmarks
| Model | Code / weights licence | Points | Reported accuracy |
|---|---|---|---|
| MediaPipe | Apache-2.0 / Apache-2.0 | 478 + 52 blendshapes + 4×4 transform | 2.62% IOD (tracking), 3.24% first frame (human annotators 2.56%); evaluated by region, gender, Fitzpatrick type; no age evaluation; not for >80° head turn |
| Apple Vision | OS framework | 76/65; roll/yaw (10.14+), pitch (12+) | not published |
| dlib 68 | Boost / 300-W non-commercial | 68 | – |
| FAN | BSD-3 / not stated | 68 2D/3D | AFLW2000-3D NME 3.76 |
| SPIGA | BSD-3 / not stated | 98/68 | WFLW 4.06 (pose 7.14); 300W private 2.03; COFW-68 3.93 |
| PIPNet | MIT / not stated | 98/68 | 300W 3.19–3.36; WFLW 4.31–4.57 |
| HRNet | no licence file | 68/98 | 300W 3.34; WFLW 4.60 |
| InsightFace 2d106 | MIT / non-commercial research | 106 | – |
| 3DDFA_V2 | MIT / BFM academic-only | 68 + dense | AFLW2000-3D 3.51 |
| OpenFace 2/3 | CMU non-commercial | 68 | – |

## C. Segmentation
- MediaPipe multiclass (256 px): mean IoU 77.23%; skin tones 9–10: 68.25% vs 79.18% at tone 6 (model card).
- MediaPipe hair: mean IoU 81.5%; lowest region Western Africa 75.2%, highest Southern Asia 86.9%.
- FaRL LaPa parser F1 93.88–94.04; SegFace LaPa 93.03 / CelebAMask-HQ 88.96.
- BiSeNet / SegFormer face-parsing: CelebAMask-HQ non-commercial research/education only.
- Derive brows/lips/eyes from mesh polygons; disclose skin-tone and hair-texture accuracy gaps.

## D. 3D
- MediaPipe canonical model: pose normalisation only. FLAME (single-user non-commercial; FLAME 2023 Open CC BY 4.0 but account needed), DECA/EMOCA/MICA (MPI non-commercial), Deep3DFaceRecon (BFM registration). Single-photo reconstruction cannot recover true scale.

## E. Embeddings, quality, age
DINOv2 and SigLIP Apache-2.0; OpenAI CLIP model card excludes deployment; BRISQUE in opencv_contrib (Apache-2.0); Apple faceCaptureQuality and VNCalculateImageAestheticsScoresRequest (macOS 15) measure photo quality, not attractiveness; pyiqa PolyForm allows personal research use; MiVOLO v2 CC BY-NC 4.0.

## F. Generative
LaMa Apache-2.0 (~208 MB ONNX); SD 1.5 inpainting OpenRAIL-M (UNet fp16 1.72 GB); ControlNet SD1.5 openrail (0.72 GB); SDXL inpainting OpenRAIL++ (UNet 5.1 GB; Apple SDXL base benchmark 37–46 s on M1/M2 Max, no M4 data); apple/ml-stable-diffusion MIT (macOS 13.1+). OpenRAIL bans "medical advice and medical results interpretation". FLUX.1 dev bans biometric processing → blocked; HairCLIP → avoid.

## G. Heads (`data/heads/`, SHA-256 in datasets.yaml)
- Lee Perry-Smith textured scan (CC BY 3.0, licence file checked): 9,279 vertices, 1024² colour/normal/specular maps.
- Smithsonian CC0 (Open Access records): Lincoln life masks 1860 (NPG.71.24) and 1865 (NPG.71.26), Houdon's Washington bust (NPG.78.1), Helen Keller (NPG.75.16). Untextured plaster/sculpture — geometry tests only; rescale to real units.
- three.js facecap.glb not downloaded (licence unconfirmed).

## H. Governance — see `GOVERNANCE.md`.

## Blockers
1. ~~libEGL missing~~ — resolved by the coordinator (libegl1/libgles2 installed 2026-12-02).
2. User should confirm the CFD terms or delete the norms folder.
3. Gated resources were not requested (user decision).
4. Apple Vision must be tested on the Mac.
