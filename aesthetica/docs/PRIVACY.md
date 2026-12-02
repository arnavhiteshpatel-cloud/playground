# Privacy in Aesthetica

Face photos and the measurements derived from them are sensitive personal data. This page describes, from the
code as it is today, exactly what Aesthetica stores, where it stores it, what never leaves your Mac, and how to
delete it. Where the project's governance policy (`research/datasets_models/GOVERNANCE.md`) asks for something that
is **not implemented yet**, this page says so (section 9).

## 1. Summary

* Analysis runs **only on your Mac**. The app starts a local Python engine and talks to it through a pipe. Neither
  program contains code that opens a network connection during use. There are no accounts, no telemetry, no crash
  uploads and no cloud AI services.
* The **only** network use is the installer (`scripts/install_engine.sh`, or *Install / Repair Engine…* in Settings),
  which downloads Python packages and model files. Nothing about you is sent.
* Every analysis is stored as a folder in `~/Library/Application Support/Aesthetica/library/`. It contains
  **copies of your photos** and the full results, including the landmark positions.
* You can delete one analysis or everything at any time. Nothing is encrypted by the app beyond what macOS
  provides (FileVault).
* Exports are made only when you ask for one, and have privacy options. **Known issue:** a JSON export made with
  "photos off" still contains landmark coordinates (section 6).

## 2. What never leaves the Mac, and how that is ensured

| Claim | Basis |
|---|---|
| No network access during analysis, export, simulation or browsing the Encyclopedia | A code search finds no networking code in the engine's runtime modules or in the app. The engine is started with `HF_HUB_OFFLINE=1` and `AESTHETICA_OFFLINE=1`, and only a fixed list of environment variables is passed to it (`app/Sources/AestheticaCore/Engine/EngineLocator.swift`). The HTML export loads no external resources (Content-Security-Policy `default-src 'none'`). |
| No telemetry or analytics | No such code or SDK exists in the app or the engine. |
| The installer sends nothing about you | It only downloads packages from PyPI, model files from the URLs in `registry/models.yaml` (verified by SHA-256) and, if it uses `uv`, a Python 3.12 build through `uv python install`. |

**Limitation:** this is a property of the code, not something macOS enforces. The app is ad-hoc signed and **not
sandboxed**, so the operating system would not stop a future change from using the network (section 9). To check
for yourself, you can watch network activity with a firewall tool while analysing.

## 3. What is stored where

Default root: `~/Library/Application Support/Aesthetica/` (it can be changed with the `AESTHETICA_HOME` environment
variable). The library part (`library/` and `index.json`) moves if you choose another location in **Settings →
Storage**.

| Path | Contents | Personal data? |
|---|---|---|
| `engine/` | Python venv, `models/`, `registry/`, `research/`, `knowledge/`, `install_manifest.json`, `models_status.json`, `simulate_capabilities.json` | No. The manifest records the engine version, Python version, machine type, the path of the project folder you installed from, and the install time. |
| `settings.json` | Your preferences (defaults, export defaults, capture options, optional Python path, optional library location) | Your chosen default sex presentation and preferences; no images. |
| `index.json` | One entry per analysis: title (taken from the first input's file name), input file names, dates, state, result status, overall score or "withheld", the sex presentation you chose, engine version, error message if it failed, whether you made corrections | Yes: file names, score. It is a cache that is rebuilt from the folders if missing. |
| `library/<id>/inputs/` | **Byte-for-byte copies** of the photos and videos you analysed (also for analyses that were cancelled or failed; they stay until you delete the entry) | **Yes.** The copies keep *all* original file metadata, including GPS location if your camera recorded it (section 9). |
| `library/<id>/inputs/<input>_geometry.npz` | Landmark positions, their test-time-augmentation samples and spreads, visibility, camera pose, normalised landmarks | Yes (face geometry). |
| `library/<id>/result.json` | The full analysis: for each input a selected subset of the camera metadata (see below), the 478 landmark positions with uncertainties, the 8 strongest expression coefficients, pose, camera estimates, quality issues and metrics; then all measurements, region descriptions, the assessment (score, interval, tiers), guidance, recommendations, fusion and video-selection reports, 3D reconstruction metadata, limitations and versions | Yes |
| `library/<id>/artifacts/` | `<input>_landmarks.png` (your photo with the landmark mesh drawn on it) and `<input>_normalized.png` | Yes (face imagery) |
| `library/<id>/reconstruction/` | `face_mesh.json` and `face_mesh.obj`: the reconstructed 3D face mesh in millimetres | Yes (face geometry) |
| `library/<id>/thumbnail.jpg` | Small preview of the first photo | Yes |
| `library/<id>/overrides.json`, `result_recomputed.json`, `recompute_response.json` | Your manual landmark corrections and any corrected result | Yes |
| `library/<id>/simulations/` | Style Lab images (labelled SIMULATION) and JSON sidecars | Yes |
| `library/<id>/exports/` | A copy of every export you made for this analysis (file mode 0600: readable only by you) | Yes |
| `captures/capture-<timestamp>/` | Photos (`frontal.jpg`, `three_quarter_left_side.jpg`, …) and `head_turn.mov` from guided Capture | **Yes.** They stay here until you **Discard captures** or **Delete All Data**, even after they were analysed (analysing copies them into the library). |

**Camera metadata kept in `result.json`.** The engine reads the metadata it needs to model the camera (focal
length, 35 mm equivalent, orientation, zoom, image size) and to spot editing or beauty apps. It also records make,
model, lens, software and capture time, plus file traits (format, size, SHA-256 hash of the file, JPEG quality
estimate). **GPS coordinates, serial numbers, owner/artist fields and maker notes are never copied** into
`result.json`; only the fact that GPS data was present (`has_gps`) is recorded (`engine/aesthetica/io/exif.py`).

**Not stored anywhere:**

* The SigLIP image embedding that drives the score exists only in memory during the analysis and is never written
  to `result.json` (decision D-017, `pipeline.py`).
* Mean skin colour (skin tone) never leaves the skin-statistics function; only evenness statistics are used.
* No age, ethnicity, sex, health or identity estimate is made, so none is stored.
* **Photo Lab** results and Capture quick checks are not saved; the engine reads your files where they are.

## 4. Logs

* The engine writes its log to standard error only. By design it contains no image data and no landmark
  coordinates. It can contain input ids, stage names, timings and error messages, and error messages may mention a
  file name.
* The app keeps the last 300 log lines **in memory** (shown in **Settings → Analysis engine → Recent engine log**)
  and does not write them to disk. If an analysis fails, the error message is stored with that analysis in
  `index.json`.
* The installer's output is shown in Settings while it runs and is not saved by the app. The installer writes
  `models_status.json` and `install_manifest.json`, which contain no personal data apart from the project path.

## 5. Deleting data

| What | How | What it removes |
|---|---|---|
| One analysis | Library → select → ⌘⌫ (or right-click → Delete…) | The whole `library/<id>/` folder (copied photos, results, geometry, artefacts, mesh, corrections, simulations, exports) and its `index.json` entry. The app only ever deletes inside its own library folder. |
| Guided captures | Capture → **Discard captures** | The current capture session's files |
| Everything | **Settings → Privacy → Delete All Data…** | All analyses, `index.json` and all captures. Keeps `settings.json` and the engine (they hold no face data). |
| Absolutely everything | Quit the app, then `rm -rf ~/Library/Application\ Support/Aesthetica` (and your custom library folder, if any) | Engine, models, settings, library, captures |

Things to know:

* **Backups.** If you use Time Machine (or another backup tool), copies of your library will be in your backups.
  The app does not exclude its folder from backups. Delete them from the backup too if needed, or exclude the
  folder in your backup settings.
* **Exports you saved elsewhere** (the location you picked in the Save dialog) are not tracked or deleted by the
  app.
* **Your original photos** (outside the app) are never modified or deleted by the app.
* Deleting files on an SSD does not guarantee they cannot be recovered forensically. FileVault (full-disk
  encryption) protects them at rest.

## 6. Exports

An export is created only when you press **Export…** (⌘E). The engine writes it to `library/<id>/exports/`
(readable only by you); then you choose where to save a copy.

Options in the app's export sheet (defaults come from **Settings → Privacy**, and both are **off** by default):

| Option | When off |
|---|---|
| Include photos and landmark positions | PDF and HTML contain **no face imagery** (no photos, crops, thumbnails, overlays). JSON contains no artefact file paths or mesh path. **But see the known issue below.** |
| Include camera metadata (EXIF) | Device, lens, software, capture time, file hash and every other EXIF field are removed, including where those strings were quoted in messages. |

Always applied, whatever the options:

* Photos placed in an export are re-encoded from pixels, so no original metadata (GPS, thumbnails, colour profiles)
  is carried along.
* Absolute file paths on your Mac are shortened to the file name.
* The HTML file loads nothing from the internet.
* The export lists the privacy settings used and the fields removed.

The engine also supports `include_landmarks` and `include_source_names` (replace file names with "Photo 1", …). The
current app does not offer these two switches.

> **Known issue (to be fixed in the app).** The app's switch "Include photos and landmark positions" sends only
> `include_photos` to the engine. With the switch off, the engine still includes landmark coordinates (it defaults
> to `include_landmarks: true`). PDF and HTML show no face imagery, but a **JSON export still contains the 478
> landmark coordinates of each photo**, and its own privacy statement says "Landmark coordinates and overlays
> included." This was verified on 2026-12-02 with `aesthetica.report.export(..., format="json", privacy={"include_photos": false, "include_exif": false})`.
> Until the app passes `include_landmarks: false` with that switch, treat JSON exports as containing face geometry.
> (The app's own fallback JSON export, used only when the engine has no export function, does remove the
> landmarks.)

Once you share an export, it is outside Aesthetica's control.

## 7. The consent check

Before the first analysis or Photo Lab comparison of each app session, you must confirm: *"The person in these
photos is an adult (18+) who has consented to this analysis."* The confirmation is not stored and is asked again
in the next session. No automatic age estimation is used, because it is unreliable near 18 (decision D-014).

Analysing other people's photos is your responsibility. Face geometry can count as biometric data under some laws
(for example Illinois BIPA and GDPR Art. 9; GDPR exempts purely personal or household activity). The project's
governance notes list these without giving legal advice. Get explicit consent and analyse only adults.

## 8. Sensitive inferences that are never made

* **Sex presentation** is chosen by you for each analysis and only selects the reference data. It is never
  inferred from the image.
* **Ethnicity, race and skin tone** are never inputs. Group labels in the reference data were used only to
  *audit* the model for bias (`docs/METHODOLOGY.md` §8).
* **Age, health, weight and personality** are not estimated. Weight topics appear in recommendations only if you
  ask for them.
* **Identity**: no face recognition, no identity embeddings, no search. The multi-photo "same person?" note
  compares measurements only.

## 9. Policy versus implementation (honest gaps)

The governance document describes a stricter target design. Current state:

| Policy item (`GOVERNANCE.md`) | Implemented? |
|---|---|
| Local processing, no cloud, no telemetry | **Yes** |
| No face recognition or identity embeddings | **Yes** |
| GPS, serials and maker notes not copied into results | **Yes** (in `result.json`) |
| Per-analysis delete and "delete all" | **Yes** |
| Logs without pixels or landmarks | **Yes** (by design; file names can appear in error messages) |
| App sandboxed **without** network entitlement, so "offline" is enforced by macOS | **No.** The app is ad-hoc signed and not sandboxed. |
| Encryption at rest with a Keychain key and "crypto-shredding" on delete | **No.** Files are stored unencrypted; rely on FileVault. |
| Library excluded from iCloud and Time Machine backups | **No** (section 5) |
| Strip GPS, serials and maker notes from the *stored copy* of each photo | **No.** `inputs/` holds byte-identical copies. |
| Option "don't keep originals" | **No.** Copies are always kept until you delete the analysis. |
| Exports covered by the same privacy rules | **Partly** (section 6 known issue) |

These gaps are listed for the maintainer in [MAINTENANCE.md](MAINTENANCE.md#12-known-limitations-and-open-items).

## 10. Development data (only relevant if you maintain the project)

The rated reference datasets (Face Research Lab London Set, 3DSK), the Chicago Face Database norms, the head scans,
cached embeddings and fetched papers live in `data/` and `research/**/_cache/`, which are git-ignored. They are
never committed, bundled into the app, uploaded or redistributed (decision D-006). The repository is public, so
only synthetic faces and renders of the CC BY head scan may appear in committed figures. Real-face validation
outputs stay in `validation/out/` (git-ignored).
