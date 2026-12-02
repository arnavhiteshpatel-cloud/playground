# Aesthetica - Data, Model & Privacy Governance (v1, 2026-12-02, Team 15)

Scope: a local, offline macOS app used by one consenting adult to analyse their own face, plus the development
artefacts (datasets, models, validation renders) used to build and calibrate it. This is an engineering policy, not
legal advice. Where a rule depends on law, the relevant regime is named so the owner can check it.

## 1. Principles
1. **Local only.** No image, landmark, embedding, score or log leaves the Mac. No cloud APIs, no telemetry, no crash
   upload. The shipped app should be sandboxed **without** the `com.apple.security.network.client` entitlement so
   "offline" is enforced by the OS, not by convention.
2. **Self-analysis by a consenting adult.** The app analyses the owner's own photos. First-run attestation: "I am 18 or
   older and will only analyse photos of myself (or of adults who have consented)." No minors, ever.
3. **No identity capability.** No face recognition, re-identification, face search or identity embeddings. Models
   bundling recognition heads (e.g. InsightFace `buffalo_*`) are excluded (see registry/models.yaml).
4. **Minimum data.** Keep the fewest, smallest artefacts that the feature needs; derived numbers over pixels.
5. **Provenance for everything.** Every model and dataset has a registry entry with source, licence, SHA-256 and
   allowed use. Unregistered artefacts are not loaded.

## 2. Data classification
| Class | Examples | Sensitivity | Default retention |
|---|---|---|---|
| P0 raw capture | user photos / video frames | biometric source data | until user deletes; option "don't keep originals" |
| P1 derived geometry | 478-pt landmarks, blendshapes, pose, masks | biometric ("face geometry") | with the session |
| P2 derived scores | ratios, quality metrics, calibrated estimates | personal, sensitive | with the session |
| P3 simulations | generated before/after images | personal; synthetic | not saved unless user saves |
| D datasets | London Set, 3DSK, CFD norms | third-party personal data under licence | dev machine only, never in app bundle |
| M models | .task/.tflite/.mlpackage | licensed software | pinned by SHA-256 |

Legal hooks to be aware of (owner to confirm applicability): face geometry is a "biometric identifier" under Illinois
BIPA ("scan of ... face geometry"); GDPR Art. 4(14) defines biometric data and Art. 9 restricts it, while Art. 2(2)(c)
exempts purely personal/household activity; several US state laws (e.g. Texas CUBI, Washington) and CCPA/CPRA
"sensitive personal information" also cover biometrics. Analysing **other people's** photos removes the "own data"
framing - require explicit consent and keep it off by default.

## 3. Storage
- Location: the app's sandbox container (`~/Library/Containers/<bundle-id>/Data/Library/Application Support/`).
- Encryption at rest beyond FileVault: per-install AES-GCM key (CryptoKit) stored in the Keychain
  (`kSecAttrAccessibleWhenUnlockedThisDeviceOnly`, non-synchronisable); P0/P1/P2 files encrypted with it.
- Exclude the store from iCloud and (optionally) Time Machine (`URLResourceValues.isExcludedFromBackup = true`).
- On import: strip EXIF GPS, device serials and maker notes from the stored copy; keep only fields needed for optics
  (focal length, 35 mm equivalent, lens model, image size, orientation) in a separate metadata record.
- Never write P0-P2 to shared `/tmp`, the clipboard, or Spotlight-indexed folders; use the sandbox container's own
  temporary directory, encrypt anything that persists, and delete temp files as soon as processing ends.
- Development container / Linux: datasets live only in `data/` and models in `models/`, both git-ignored. No dataset
  file may be committed, pasted into issues, or uploaded to any service (including AI image services - explicitly
  prohibited by the CFD terms).

## 4. Deletion
- Per-session "Delete" and global "Delete all my data" in the UI; also delete on app uninstall instructions.
- SSDs/APFS make overwriting unreliable; use **crypto-shredding**: delete the Keychain key, then the files. After key
  deletion the ciphertext is unrecoverable.
- Deleting a session deletes P0-P3 and any cached thumbnails/embeddings derived from it.
- Development data: `data/<dataset>/` can be removed wholesale; the registry records what was downloaded so deletion
  can be verified (file list + SHA-256 in `verification.json` / registry).

## 5. Logging
- Logs contain **no pixels, landmarks, embeddings, scores, file names of user photos or EXIF**. Allowed: app version,
  model IDs + SHA-256, timings, error codes, quality-gate pass/fail flags.
- Use `os_log`/`Logger` with `privacy: .private` for anything user-derived; disable verbose logging in release.
- No analytics SDKs; no crash-report upload (leave Apple's opt-in system-level setting to the user).
- Debug image dumps only behind a developer flag, written into the encrypted store, auto-deleted after 24 h.

## 6. Model provenance & integrity
- Source of truth: `registry/models.yaml` (source URL, licence of code and weights, version, size, SHA-256, model card,
  demographic evaluation, recommended flag).
- Acquisition: download only from the primary publisher (e.g. Google MediaPipe on `storage.googleapis.com/mediapipe-models`
  or the official `litert-community` HF mirror); record SHA-256 immediately; keep model-card PDFs alongside
  (`models/mediapipe/model_cards/`). The four MediaPipe models were fetched from both sources and are byte-identical.
- Load-time check: the app computes SHA-256 of each bundled model at first launch (and after updates) and refuses to
  run a model whose hash is not in the embedded manifest. Models ship inside the code-signed app bundle, so macOS code
  signing also protects them from tampering.
- Updates: a new model version = new registry entry + new hash + re-run of the validation suite (landmark error on the
  London/3DSK templates, segmentation IoU on rendered heads, pose error on 3D-head renders). Never auto-update.
- Licence gate: only PERMISSIVE models ship (Apache-2.0/MIT/BSD/CC0/CC-BY or OS frameworks). NC-licensed models are
  allowed only in offline validation scripts on the developer machine, never bundled.
- Use-restriction gate: models whose terms prohibit "biometric processing" (FLUX.1 [dev] family) are excluded;
  OpenRAIL-M/++ diffusion models may be used only with their Attachment A restrictions honoured (no medical advice or
  medical results interpretation; no exploitation of vulnerabilities based on age or physical characteristics).

## 7. Dataset usage constraints
| Dataset | Allowed here | Hard constraints |
|---|---|---|
| Face Research Lab London Set (CC BY 4.0) | calibration + validation | attribution (DeBruine & Jones 2017, doi:10.6084/m9.figshare.5047666); consent scope = studies & illustrating research; exclude ids 031/135 (no age) in strict mode; no identity use |
| 3DSK face set (CC BY 4.0, OSF a3947) | calibration + validation | attribution; photo-vendor provenance caveat -> keep local, no publication of images |
| CFD 3.0.1 norms (no images) | validation statistics only | non-commercial scientific research only; no publication or redistribution of the materials; acknowledge in any write-up; adult rows only (CFD-MR/CFD-INDIA with AgeSelf >= 18) by default |
| Smithsonian 3D (CC0) / Lee Perry-Smith (CC BY 3.0) | rendering validation | attribute Lee Perry-Smith / Infinite-Realities |
| Everything marked `usable_for_project: none` | nothing | do not download, mirror, or use; do not submit request forms on the owner's behalf |

Rules that apply to every dataset:
- **Minors:** subjects under 18, or subjects whose age is unknown in a dataset that documents minors, are never used for
  attractiveness calibration. Age filtering by an apparent-age model is **not** an acceptable substitute for labels
  (several-year errors around 18 are typical) - such datasets stay out.
- Calibration artefacts that ship in the app (e.g. regression coefficients, percentile tables) must be derived only
  from datasets whose licence permits it (London, 3DSK). CFD-derived numbers stay in validation reports on the dev
  machine unless the copyright holder gives written consent.
- Ratings describe the raters, not the person: any score shown must carry the rater-population description and the
  measured disagreement (London: single-rater ICC(3,1) ~0.34; 3DSK ~0.27-0.29).
- No dataset image is ever fed to a generative model for training/fine-tuning.

## 8. Generated simulations
- Label every simulated image in-UI and in file metadata ("SIMULATED - not a prediction"); do not save by default.
- No surgical/medical outcome claims; keep to grooming, hair, lighting, posture, glasses, photography changes.
- Simulations run on-device only (LaMa / SD-1.5 + ControlNet via Core ML).

## 9. Wellbeing safeguards (product governance)
- No single "score as truth"; always show uncertainty and rater disagreement; avoid ranking against others.
- Offer a "hide scores" mode; avoid language that encourages invasive procedures; link to neutral information on body
  image concerns where relevant.

## 10. Checklist before any release build
- [ ] Every bundled model hash matches registry and manifest; licences PERMISSIVE.
- [ ] App sandbox has no network entitlement; Little Snitch/`nettop` shows zero connections in a smoke test.
- [ ] No dataset files in the bundle (`find *.app -name '*.jpg'` shows only UI assets).
- [ ] Logs reviewed for user-derived content.
- [ ] Delete-all verified (key removed, files gone).
- [ ] Attribution screen lists CC BY sources (London Set, 3DSK, Lee Perry-Smith) and Apache-2.0 notices (MediaPipe).
