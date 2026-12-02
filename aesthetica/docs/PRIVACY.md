# Privacy in Aesthetica

Face photos and the measurements derived from them are sensitive personal data. This page describes, from the
code as it is today, exactly what Aesthetica stores, where it stores it, what never leaves your Mac, and how to
delete it. Where the project's governance policy (`research/datasets_models/GOVERNANCE.md`) asks for something that
is **not implemented yet**, this page says so (section 9). Independent checks of these claims are summarised in
[AUDIT.md](AUDIT.md).

## 1. Summary

* Analysis runs **only on your Mac**. The app starts a local Python engine and talks to it through a pipe. There
  are no accounts, no crash uploads and no cloud AI services, and Aesthetica's own code opens no network connection
  during use.
* One third-party library did try to: the adversarial audit found that Google's MediaPipe library (used for face
  landmarks and segmentation) sends **usage logs to `play.googleapis.com`** whenever a model is loaded. Aesthetica
  now blocks this in two layers: on macOS the app runs the engine in a **deny-network sandbox** and says so in
  Settings only after checking that it works, and in every case the engine sends all web traffic to a closed local
  port (decision D-019, section 2).
* The **only** network use is the installer (`scripts/install_engine.sh`, or *Install / Repair Engine…* in Settings),
  which downloads Python packages and model files. Nothing about you is sent.
* Every analysis is stored as a folder in `~/Library/Application Support/Aesthetica/library/`. It contains
  **copies of your photos** (with GPS location removed) and the full results, including the landmark positions.
  The library is excluded from Time Machine backups by default.
* You can delete one analysis or everything at any time. Nothing is encrypted by the app beyond what macOS
  provides (FileVault).
* Exports are made only when you ask for one. Photos, landmark coordinates, camera metadata and original file
  names are each **off by default** (section 6).

## 2. What never leaves the Mac, and how that is ensured

| Claim | Basis |
|---|---|
| The engine cannot reach the network on macOS | The app launches the engine as `/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' <python> -m aesthetica serve` (`app/Sources/AestheticaCore/Engine/EngineLocator.swift`, `EngineSandbox`). When the engine starts, the app runs a probe inside the same sandbox that tries to open a connection; only when the operating system refuses it does **Settings** show "The analysis engine runs with network access denied (macOS sandbox profile, verified when it started)." Otherwise Settings shows an orange warning. Verified on GitHub's macOS machines: the probe was refused, and the self-test, a real analysis and a landmark recompute all ran inside the sandbox (`docs/TESTING_LOG.md`, run 46831115085). |
| A second, independent block | Whatever launches it, the engine command line (`python -m aesthetica …`) points every proxy variable (`HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY`, `GRPC_PROXY`, lower-case forms) at `http://127.0.0.1:9`, where nothing listens, and clears `NO_PROXY` before any model is loaded (`engine/aesthetica/offline.py`). Proxy-aware traffic, including MediaPipe's usage logging, then fails on the Mac itself, with no DNS lookup. The app sets the same variables. Developers can switch this off with `AESTHETICA_ALLOW_NETWORK=1`; the app removes that variable. Verified with `strace` on Linux (adversarial audit A-11). |
| No other network code | A code search finds no networking code in the engine's runtime modules or in the app. The engine also gets `HF_HUB_OFFLINE=1` and `AESTHETICA_OFFLINE=1`, and only a fixed list of environment variables. The HTML export loads no external resources (Content-Security-Policy `default-src 'none'`). |
| No telemetry or analytics of Aesthetica's own | No such code or SDK exists in the app or the engine. MediaPipe's built-in usage logging is blocked as described above. |
| The installer sends nothing about you | It only downloads packages from PyPI, model files from the URLs in `registry/models.yaml` (verified by SHA-256) and, if it uses `uv`, a Python 3.12 build through `uv python install`. |

**Limitations.** The sandbox covers the **engine**, which is the only part that handles images in Python. The
**app itself** is ad-hoc signed and not App-Sandboxed, so macOS would not stop a future change to the app from
using the network (section 9). If you run the engine yourself from Python code instead of through `python -m
aesthetica`, the proxy block is not applied automatically (call `aesthetica.offline.enforce_offline()` first). To
check for yourself, watch network activity with a firewall tool while analysing.

## 3. What is stored where

Default root: `~/Library/Application Support/Aesthetica/` (it can be changed with the `AESTHETICA_HOME` environment
variable). The library part (`library/` and `index.json`) moves if you choose another location in **Settings →
Storage**.

| Path | Contents | Personal data? |
|---|---|---|
| `engine/` | Python venv, `models/`, `registry/`, `research/`, `knowledge/`, `install_manifest.json`, `models_status.json`, `simulate_capabilities.json` | No. The manifest records the engine version, Python version, machine type, the path of the project folder you installed from, and the install time. |
| `settings.json` | Your settings (analysis defaults, export defaults, backup exclusion, capture options, optional Python path, optional library location) and your default answers to the suggestions questionnaire | Your chosen default sex presentation and your questionnaire answers (which can include self-reported age band, habits and concerns); no images. |
| `index.json` | One entry per analysis: title (taken from the first input's file name), input file names, dates, state, result status, overall score or "withheld", the sex presentation you chose, engine version, error message if it failed, whether you made corrections | Yes: file names, score. It is a cache that is rebuilt from the folders if missing. |
| `library/<id>/inputs/` | **Copies** of the photos and videos you analysed (also for analyses that were cancelled or failed; they stay until you delete the entry). Photos are copied **without GPS location**: the image data is copied unchanged and only the metadata is rewritten (`kCGImageMetadataShouldExcludeGPS`, `app/Sources/AestheticaApp/Support/ImageLoader.swift`). Camera, lens and focal-length data are kept, because the analysis needs them. If a format does not allow this lossless rewrite, the photo is copied as it is and the app tells you. Videos (.mov, .mp4, .m4v) are copied **without location** too: a passthrough export rewrites only the container metadata and copies the frames without re-encoding (`VideoLocationStripper.swift`); the copy is checked afterwards, and if location cannot be removed or the check fails (or for other containers), the video is copied as it is and the app tells you. | **Yes.** Other metadata, such as the camera serial number or maker notes, stays in the photo copies; video copies keep metadata other than location unless the system sharing filter drops it. |
| `library/<id>/inputs/<input>_geometry.npz` | Landmark positions, their test-time-augmentation samples and spreads, visibility, camera pose, normalised landmarks | Yes (face geometry). |
| `library/<id>/result.json` | The full analysis: for each input a selected subset of the camera metadata (see below), the 478 landmark positions with uncertainties, the 8 strongest expression coefficients, pose, camera estimates, quality issues and metrics; then all measurements, region descriptions, the assessment (score, interval, tiers), guidance, recommendations, fusion and video-selection reports, 3D reconstruction metadata, limitations and versions | Yes |
| `library/<id>/artifacts/` | `<input>_landmarks.png` (your photo with the landmark mesh drawn on it) and `<input>_normalized.png` | Yes (face imagery) |
| `library/<id>/reconstruction/` | `face_mesh.json` and `face_mesh.obj`: the reconstructed 3D face mesh in millimetres | Yes (face geometry) |
| `library/<id>/thumbnail.jpg` | Small preview of the first photo | Yes |
| `library/<id>/overrides.json`, `result_manual.json` | Your manual landmark corrections and the analysis recomputed with them (`result.json` is never changed). Older engines' answers are kept as `result_recomputed.json` or `recompute_response.json` | Yes |
| `library/<id>/simulations/` | Style Lab images (labelled SIMULATION), JSON sidecars and `registry.json` (perceptual hashes of each simulation, no pixels, used to refuse copies of simulations as analysis input) | Yes |
| `simulation_index.json` (in the root folder) | The folder paths of analyses that have simulations, so their hash registries can be found | Paths only |
| `~/Library/Caches/Aesthetica/` (outside the root folder; `AESTHETICA_CACHE_DIR`) | The engine's performance calibration record and Core ML's compiled-model cache (`engine/aesthetica/perf.py`, [PERFORMANCE.md](PERFORMANCE.md)). Deleting it only returns the engine to CPU mode | No. The calibration uses the bundled synthetic test face |
| `library/<id>/exports/` | A copy of every export you made for this analysis (file mode 0600: readable only by you) | Yes |
| `captures/capture-<timestamp>/` | Photos (`frontal.jpg`, `three_quarter_left_side.jpg`, …) and `head_turn.mov` from guided Capture | **Yes.** They stay here until you **Discard captures** or **Delete All Data**, even after they were analysed (analysing copies them into the library). |

**Camera metadata kept in `result.json`.** The engine reads the metadata it needs to model the camera (focal
length, 35 mm equivalent, orientation, zoom, image size) and to spot editing or beauty apps. It also records make,
model, lens, software and capture time, plus file traits (format, size, SHA-256 hash of the file, JPEG quality
estimate). **GPS coordinates, serial numbers, owner/artist fields and maker notes are never copied** into
`result.json`; only the fact that GPS data was present (`has_gps`) is recorded (`engine/aesthetica/io/exif.py`).

**Not stored anywhere:**

* The SigLIP image embedding that drives the score exists only in memory during the analysis and is never written
  to `result.json` (decision D-017, `pipeline.py`). The same holds for the multi-photo "same person?" check (decision
  D-020): embeddings are compared only among the inputs of one analysis and are never stored or compared with
  anything else. `result.json` receives only the rounded similarity of each pair of your inputs and the decision.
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

* **Backups.** By default the app marks its `library/` and `captures/` folders as excluded from backups
  (**Settings → Privacy → Exclude the library from Time Machine backups**; it uses macOS's standard "exclude from
  backup" flag, which Time Machine honours). Other backup tools may ignore that flag, and backups made before the
  exclusion still hold copies. Delete them from the backup too if needed.
* **Exports you saved elsewhere** (the location you picked in the Save dialog) are not tracked or deleted by the
  app.
* **Your original photos** (outside the app) are never modified or deleted by the app.
* Deleting files on an SSD does not guarantee they cannot be recovered forensically. FileVault (full-disk
  encryption) protects them at rest.

## 6. Exports

An export is created only when you press **Export…** (⌘E). The engine writes it to `library/<id>/exports/`
(readable only by you); then you choose where to save a copy.

Options in the app's export sheet (defaults come from **Settings → Privacy**, and all four are **off** by default).
The app sends all four settings to the engine explicitly (`ExportPrivacy` in
`app/Sources/AestheticaCore/Engine/EngineAPI.swift`; the filter is `engine/aesthetica/report/privacy.py`):

| Option | When off |
|---|---|
| Include photos | PDF and HTML contain **no face imagery** (no photos, crops, thumbnails, overlays). JSON contains no artefact file paths or mesh path. |
| Include landmark coordinates | No landmark positions, uncertainties or samples, no measurement construction geometry, no profile silhouettes, no mesh vertices, no face boxes and no manual landmark corrections, in any format (adversarial audit V2-06 checked face boxes and corrections). |
| Include camera metadata (EXIF) | Device, lens, software, capture time, file hash and every other EXIF field are removed, including where those strings were quoted in messages. Camera *estimates* (distance, focal length used in the analysis) stay. |
| Include original file names | File names are replaced with neutral names ("Photo 1", …), also inside messages. |

Always applied, whatever the options:

* Photos placed in an export are re-encoded from pixels, so no original metadata (GPS, thumbnails, colour profiles)
  is carried along.
* Absolute file paths on your Mac are shortened to the file name.
* The HTML file loads nothing from the internet.
* The export lists the privacy settings used and the fields removed.

If you call the engine yourself (command line or JSON-RPC) without privacy settings, its own defaults apply:
photos, landmarks and file names **included**, EXIF excluded. The app never relies on these defaults.

The app also has a simpler fallback JSON export, used only when the installed engine has no export function. Its
filter is weaker than the engine's (adversarial audit B-10, open); update the engine rather than relying on it.

Error messages and limitations stored *on your Mac* can contain absolute file paths (audit B-14). Exports shorten
or remove them.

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
* **Identity**: no face recognition, no stored identity embeddings, no search, no gallery. The multi-photo "same
  person?" check (decision D-020) compares an in-memory appearance embedding of each input **only with the other
  inputs of the same analysis**, to avoid mixing two people in one result. Nothing is identified or kept.

## 9. Policy versus implementation (honest gaps)

The governance document describes a stricter target design. Current state:

| Policy item (`GOVERNANCE.md`) | Implemented? |
|---|---|
| Local processing, no cloud, no telemetry | **Yes.** MediaPipe's built-in usage logging is blocked (section 2) |
| No face recognition or identity embeddings | **Yes.** The same-subject check compares in-memory embeddings within one analysis only (D-020) |
| GPS, serials and maker notes not copied into results | **Yes** (in `result.json`) |
| Per-analysis delete and "delete all" | **Yes** |
| Logs without pixels or landmarks | **Yes** (by design; file names can appear in error messages) |
| "Offline" enforced by macOS | **Partly.** The engine runs in a deny-network `sandbox-exec` profile (verified at start-up and in CI). The app itself is ad-hoc signed and not App-Sandboxed. |
| Encryption at rest with a Keychain key and "crypto-shredding" on delete | **No.** Files are stored unencrypted; rely on FileVault. |
| Library excluded from iCloud and Time Machine backups | **Yes for Time Machine** (on by default; section 5). The default library location is not an iCloud-synced folder. |
| Strip GPS, serials and maker notes from the *stored copy* of each photo | **Partly.** GPS is removed from photo copies and location from .mov/.mp4/.m4v video copies (verified; the app warns when it cannot); serials and maker notes are kept in photos; other video containers are copied unchanged, with a warning. |
| Option "don't keep originals" | **No.** Copies are always kept until you delete the analysis (audit B-11). |
| Exports covered by the same privacy rules | **Yes** for engine exports (all four options off by default); the app's fallback JSON export is weaker (B-10) |

These gaps are listed for the maintainer in [MAINTENANCE.md](MAINTENANCE.md#12-known-limitations-and-open-items).

## 10. Development data (only relevant if you maintain the project)

The rated reference datasets (Face Research Lab London Set, 3DSK), the Chicago Face Database norms, the head scans,
cached embeddings and fetched papers live in `data/` and `research/**/_cache/`, which are git-ignored. They are
never committed, bundled into the app, uploaded or redistributed (decision D-006). The repository is public, so
only synthetic faces and renders of the CC BY head scan may appear in committed figures. Real-face validation
outputs stay in `validation/out/` (git-ignored).
