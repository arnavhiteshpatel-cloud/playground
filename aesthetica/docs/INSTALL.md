# Installing Aesthetica

This guide takes you from nothing to a running app. It also covers updating, uninstalling and fixing common
problems. Every command below is taken from the project's own scripts (`scripts/install_engine.sh`,
`scripts/build_app.sh`) and the CI workflow (`.github/workflows/macos.yml`).

Aesthetica has two parts that are installed separately:

1. **The analysis engine.** This is a Python package installed into its own virtual environment ("venv") under
   `~/Library/Application Support/Aesthetica/engine/`, together with verified model files. It is installed by
   `scripts/install_engine.sh`, which is the only step that needs the internet.
2. **The app** (`Aesthetica.app`). This is a native SwiftUI program. You build it from source with
   `scripts/build_app.sh`, or download it from a CI run. The app finds the engine automatically and starts it when
   needed.

---

## 1. Requirements

| Item | Requirement | Notes |
|---|---|---|
| Mac | Apple Silicon (M1 or later) | The engine also runs on Linux and Intel for development, but the app targets Apple Silicon. |
| macOS | 14 (Sonoma) or later | `LSMinimumSystemVersion 14.0` in `app/Sources/AestheticaApp/Info.plist`. |
| To build the app | Xcode 16 or later | `app/README.md` requires Xcode 16+. CI builds with the newest stable Xcode on GitHub's `macos-latest` runner; the recorded run used Xcode 26.6 / Swift 6.3.3. Building with only the Command Line Tools has not been tested, and `swift test` needs XCTest, which comes with Xcode. |
| Python | 3.10, 3.11 or 3.12, **or** `uv` | The installer rejects other versions. If `uv` is on your `PATH` it installs Python 3.12 for you. Otherwise it looks for Homebrew or python.org installs of 3.12/3.11/3.10. The macOS system `python3` (3.9) is too old. |
| Internet | During installation only | PyPI packages plus the model downloads below. Afterwards everything runs offline. |
| Disk space | About 0.4 GB of models, plus the Python packages, plus your library | The five downloaded model files total 392,961,647 bytes (≈ 393 MB, see [MODELS.md](MODELS.md)). On the Linux development machine the main Python packages take roughly 0.5 GB; the size on macOS has not been measured. Each analysis stores copies of your photos plus results. |
| Camera (optional) | Built-in, external or Continuity Camera | Only for the guided Capture screen. You can always import photos instead. |

---

## 2. Get the project folder

The project lives in the `aesthetica/` folder of the branch `claude/determined-ritchie-z0eaa9` of
`https://github.com/arnavhiteshpatel-cloud/playground`. The repository contains other, unrelated projects; you
only need `aesthetica/`.

**Option A: with git** (git is included with Xcode / the Command Line Tools):

```bash
cd ~/Developer            # or any folder you like
git clone --depth 1 --branch claude/determined-ritchie-z0eaa9 \
    https://github.com/arnavhiteshpatel-cloud/playground.git
cd playground/aesthetica
```

**Option B: without git.** On GitHub, switch to the branch `claude/determined-ritchie-z0eaa9`, then choose
**Code → Download ZIP**. Unzip it and open Terminal in the `aesthetica/` folder inside.

All commands below assume your Terminal is in this `aesthetica/` folder. Model files and datasets are *not* in the
repository (they are git-ignored); the installer downloads the models.

---

## 3. Install the analysis engine

```bash
scripts/install_engine.sh --selftest
```

What it does (it is safe to run again at any time; unchanged parts are skipped):

1. **Finds Python** 3.10–3.12. Order: `--python PATH` if given, then an existing healthy venv, then `uv` (installs
   Python 3.12), then `python3.12/3.11/3.10` on your `PATH`, Homebrew (`/opt/homebrew/bin`, `/usr/local/bin`) and
   python.org framework installs.
2. **Creates the venv** `~/Library/Application Support/Aesthetica/engine/venv`. A venv with a wrong Python version
   is recreated automatically.
3. **Installs the engine package** from `engine/` with its dependencies (MediaPipe, OpenCV, NumPy, SciPy, Pillow,
   pillow-heif, PyYAML, ReportLab, scikit-learn, onnxruntime). It reinstalls only when the engine sources change.
4. **Copies the registries** to `engine/registry/` (plus JSON copies in `registry/json/` for the app), the
   research data files to `engine/research/`, and the knowledge base to `engine/knowledge/`. It also writes a
   snapshot of the engine's simulation capabilities (`engine/simulate_capabilities.json`).
5. **Downloads and verifies the models** listed in `registry/models.yaml`: the MediaPipe face landmarker, face
   detector, multiclass and hair segmenters (≈ 21 MB together), and the SigLIP appearance model (≈ 372 MB). Every
   file is checked against the SHA-256 pinned in the registry. A file that does not match is deleted and reported.
   Local copies in `models/` (or in the folder given with `--models-from DIR`) are reused when their hash matches.
   A per-model report is written to `engine/models/models_status.json`.
6. **Smoke test.** It imports the engine and writes `engine/install_manifest.json`. With `--selftest` it also runs
   `python -m aesthetica selftest`, which checks the libraries, HEIC support, every model hash and the symmetry
   tables, and analyses a bundled synthetic face.

A good run ends with `==> Engine 0.1.0 installed in … (models: ok)`, and with `OK` from the self-test.

Installer options:

| Option | Effect |
|---|---|
| `--python PATH` | Use this interpreter (must be 3.10–3.12). |
| `--force` | Delete and recreate the venv. |
| `--skip-models` | Do not download or verify models. |
| `--models-from DIR` | Copy model files from `DIR` instead of downloading (still SHA-256-verified). |
| `--allow-unverified` | Accept registry entries without a SHA-256 (not recommended). |
| `--selftest` | Run the engine self-test at the end. |
| `--check` | Only report the installation status; change nothing. |
| `--dev` | Editable install with test tools (pytest). For development and CI. |

Exit codes: `0` success; `1` error (for example no suitable Python); `2` unknown option; `3` the engine installed
but at least one required model is missing or failed verification.

Environment variables: `AESTHETICA_HOME` changes the data root (default
`~/Library/Application Support/Aesthetica`); `AESTHETICA_SOURCE_ROOT` changes where `engine/`, `registry/` and
`research/` are read from.

> **Installing from inside the app.** The app bundle contains a copy of the installer. You can run it from
> **Settings → Analysis engine → Install / Repair Engine…**. An app started from the Finder usually gets a minimal
> `PATH` that does not include `uv` (`~/.local/bin`) or Homebrew's `bin`. The installer does check the usual
> Homebrew and python.org locations directly, but it finds `uv` only through `PATH`. If the in-app installer
> reports "no suitable Python", run `scripts/install_engine.sh` from Terminal instead. (This follows from reading
> the code; it has not been tested on a Mac.)

---

## 4. Build the app

```bash
scripts/build_app.sh
```

This runs `swift build -c release --product Aesthetica` in `app/` and assembles `dist/Aesthetica.app`. The bundle
contains the executable, `Info.plist`, the engine sources, the registries, the knowledge base (`research/**` and
`docs/*.md` for the Encyclopedia) and a copy of `install_engine.sh`. The script then signs the bundle *ad hoc*
(`codesign --force --deep -s -`), verifies the signature and creates `dist/Aesthetica.zip`.

Options (environment variables): `CONFIG=debug` for a debug build; `SKIP_SIGN=1` to skip signing; `NO_ZIP=1` to
skip the zip; `SKIP_BUILD=1 BINARY=<path>` to only assemble a bundle around an existing executable.

To build and run the core tests yourself:

```bash
cd app && swift build -c release && swift test
```

An app icon is optional. Put `app/Resources/AppIcon.icns` or `AppIcon.png` in place and rebuild.

---

## 5. First launch

```bash
open dist/Aesthetica.app
```

You can also drag `dist/Aesthetica.app` into `/Applications` first.

### Gatekeeper (ad-hoc-signed app)

The app is signed *ad hoc*. It is not signed with an Apple Developer ID and it is not notarised.

* **An app you built yourself** normally opens directly, because macOS does not quarantine files you created
  locally.
* **An app you downloaded** (for example the CI artefact, section 6) is quarantined by macOS and blocked on first
  launch. Choose one of these:
  * Control-click (right-click) the app → **Open** → **Open**. On recent macOS versions this may not be offered;
    in that case open **System Settings → Privacy & Security**, scroll to the message about Aesthetica and click
    **Open Anyway**.
  * Or remove the quarantine flag in Terminal (only for a copy you trust):
    `xattr -dr com.apple.quarantine /Applications/Aesthetica.app`

### Check that the app sees the engine

Open **Settings** (sidebar, or ⌘,). The **Analysis engine** section shows a status dot, the engine and methodology
versions, "Models: OK (verified)" and "Registries: OK". It also shows where the interpreter was found ("Location").
**Check** pings the engine and **Restart** restarts it. The footer of the sidebar shows the same status.

### Camera permission

The first time you open **Capture**, macOS asks for camera access. The request text comes from `Info.plist`:
"Aesthetica uses the camera only on your Mac … Nothing is uploaded." If you declined, enable it later in
**System Settings → Privacy & Security → Camera**. The app's message has an **Open Privacy Settings** button. The
camera only works in the bundled app; when run with `swift run`, Capture shows an explanation instead.

---

## 6. Alternative: download the app built by CI

The GitHub Actions workflow builds the app on a macOS runner. In the public repository the workflow file is
`.github/workflows/aesthetica-macos.yml` ("Aesthetica macOS — app build, core tests, engine tests"). It is
generated from `aesthetica/.github/workflows/macos.yml` and runs on pushes to the branch above that change
`aesthetica/**`, or manually ("Run workflow").

1. On GitHub open **Actions** → that workflow → a successful run.
2. Under **Artifacts** download **Aesthetica-app** (you must be signed in to GitHub). It contains `Aesthetica.zip`.
3. Unzip, move `Aesthetica.app` to `/Applications`, and handle Gatekeeper as in section 5.
4. Install the engine. Either run **Settings → Analysis engine → Install / Repair Engine…** (it uses the installer
   and engine sources bundled in the app), or run `scripts/install_engine.sh` from a project folder (section 3).

Artefacts expire after the repository's retention period (GitHub's default is 90 days). After that, re-run the
workflow or build locally.

---

## 7. After installation: fully offline

Analysis, export, simulation, Photo Lab and the Encyclopedia need no network. The app starts the engine inside a
macOS sandbox profile that denies all network access (`sandbox-exec`, decision D-019), with every proxy variable
pointed at a closed local port, `HF_HUB_OFFLINE=1`, `AESTHETICA_OFFLINE=1` and only a small set of other environment
variables. This matters because MediaPipe, one of the engine's libraries, otherwise sends usage logs to Google.

Check it once after installing: **Settings → Analysis engine** should show, in green, "The analysis engine runs
with network access denied (macOS sandbox profile, verified when it started)." An orange warning means the sandbox
is unavailable or its effect could not be confirmed; the engine's traffic is then only redirected to the closed
port. The app itself is not App-Sandboxed. Details: [PRIVACY.md](PRIVACY.md#2-what-never-leaves-the-mac-and-how-that-is-ensured).

When you run the engine from Terminal (`python -m aesthetica …`), it applies the closed-port redirection itself;
the sandbox applies only when the app starts it.

---

## 8. Running without bundling (development)

```bash
# engine from the repository's own venv (create it once with: python3.12 -m venv .venv && .venv/bin/pip install -e "engine[dev]")
AESTHETICA_DEV_ROOT=$PWD swift run --package-path app Aesthetica
```

With `AESTHETICA_DEV_ROOT` set, the app uses `<root>/.venv/bin/python3` with `PYTHONPATH=<root>/engine`, and reads
the registries and knowledge base from the checkout. The engine can also be used without the app:

```bash
.venv/bin/python -m aesthetica analyze photo.jpg --out /tmp/out --sex female      # result.json + artefacts
.venv/bin/python -m aesthetica selftest
```

(From an installed engine, use `~/Library/Application Support/Aesthetica/engine/venv/bin/python` instead.)

---

## 9. Updating

1. Get the new project folder (`git pull`, or download again).
2. Run `scripts/install_engine.sh --selftest`. It reinstalls the engine only if its sources changed, always
   recopies the registries and knowledge base, and downloads only models whose pinned hash changed.
3. Run `scripts/build_app.sh` and replace the app.

Your library is kept. Old results stay readable: they record the engine and methodology version they were made
with, and the app decodes them tolerantly.

---

## 10. Uninstalling

1. Optional: in the app use **Settings → Privacy → Delete All Data…**. This removes every analysis, copied photo,
   correction, export and capture, but keeps settings and the engine.
2. Quit the app and delete it (`/Applications/Aesthetica.app` or `dist/Aesthetica.app`).
3. Delete the data folder, which also removes the engine, models, settings and library:
   `rm -rf ~/Library/Application\ Support/Aesthetica`
4. If you moved the library elsewhere (**Settings → Storage → Change…**), delete that folder too.
5. Optional: remove the camera permission entry in **System Settings → Privacy & Security → Camera**, and delete
   the project folder.

Nothing else is installed system-wide. If you installed Python through `uv` or Homebrew for Aesthetica, you can
remove it with those tools. Note that the engine venv was created from it.

---

## 11. Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| "Analysis engine not available" / "The analysis engine is not installed. Looked for a Python interpreter at: …" | No venv at the expected path. The app looks, in order, at: the Settings override → `AESTHETICA_ENGINE_PYTHON` → `~/Library/Application Support/Aesthetica/engine/venv/bin/python3` → `$AESTHETICA_DEV_ROOT/.venv/bin/python3`. | Run `scripts/install_engine.sh`, then **Settings → Analysis engine → Check**. `scripts/install_engine.sh --check` prints the status. If you use a custom venv, set **Settings → Analysis engine → Python interpreter**. |
| Installer: `hash_mismatch` for a model, exit code 3; or self-test `[FAIL] model:<id>: sha256 MISMATCH` | The download was interrupted or altered, or the file at the source changed. | Run the installer again (bad files are deleted). Check `engine/models/models_status.json`. If you have a known-good copy, use `--models-from DIR`. **Never** edit the SHA-256 in `registry/models.yaml` to make it pass: the fitted aesthetic parameters are valid only for the exact SigLIP file. |
| "A model file is missing or failed verification … Run Settings → Engine → Install / Repair Engine." | The engine reported a model error (JSON-RPC −32002). | As above. |
| Self-test shows `[PASS] model:siglip_b16_vision_onnx: … not installed` | Missing optional models are reported as PASS with "not installed". Only the face landmarker is required for the self-test to pass. | Without the SigLIP file the score uses the geometry-only model, and male scores are then always withheld. Re-run the installer to fetch it. |
| `error: no suitable Python (3.10–3.12) was found` | Only Python 3.9 (system) or 3.13+ is installed, or `uv` is not on `PATH`. | `curl -LsSf https://astral.sh/uv/install.sh \| sh` (then open a new Terminal), or `brew install python@3.12`, or the python.org 3.12 installer. Or pass `--python /path/to/python3.12`. |
| In-app installer fails but Terminal works | The Finder-launched app's `PATH` does not contain `uv`. | Use Terminal (section 3). |
| Engine worked, then broke after removing a Python install | The venv's interpreter links to the Python it was created from. | `scripts/install_engine.sh --force`. |
| Camera screen: "Camera access is off" | Permission denied. | **System Settings → Privacy & Security → Camera** → enable Aesthetica. After rebuilding an ad-hoc-signed app, macOS may treat it as a new app and ask again. |
| Camera screen: "Camera unavailable in this build" | Started with `swift run` (no bundle, no camera usage declaration). | Use `dist/Aesthetica.app`, or import photos. |
| "Raise/lower your chin" points the wrong way | The pitch sign of Apple Vision is unverified on real hardware (`app/BUILD_STATUS.md`). | Turn on **Invert up/down guidance** in Capture. **Show sensor values** shows the raw angles. |
| Analysis is slow | Each photo goes through landmark detection with test-time augmentation (TTA), segmentation, quality checks, the simulation check, measurements, the appearance model and a 3D reconstruction. Videos: the engine screens the clip and then fully analyses up to 8 selected frames. | Measured timings are in [PERFORMANCE.md](PERFORMANCE.md) (**TODO(final numbers): performance**). The **Performance** setting offers Standard (8 passes, validated; default) and Faster (4 passes). |
| "The analysis engine did not respond to "analyze" within … seconds" | No progress message arrived within the inactivity timeout (default 10 min). | Increase **Settings → Analysis defaults → Stop waiting after … min without progress**, or analyse fewer or shorter inputs. |
| "The analysis engine stopped unexpectedly …" / "crashed repeatedly and automatic restarts are paused" | The engine process exited. After more than 3 crashes within 120 s, automatic restarts pause. | **Settings → Analysis engine → Restart**. Open **Recent engine log** to see the error, then run the installer with `--selftest`. |
| **"Score withheld"** in the report | Not an error. The engine refuses to give a number when it cannot make an honest one. | The reason is shown under the heading. Common reasons: reference panel set to "Unspecified"; no frontal photo (head turned > 20° or tilted > 20°, eyes closed or hidden, quality "insufficient", another face of similar size); photo quality too low (compression, blur, colour cast …, with retake advice); inputs that appear to show different people; male reference without the SigLIP model; 80 % interval wider than 3.2 points. See the User Manual, section 7.1. |
| Many measurements "Not measurable" | Each one lists its reason (pose outside limits, region occluded, profile photo needed, absolute scale disabled, …). | Follow the **Photo → Retake guidance** list. Millimetre measurements are always "not measurable" in this version (decision D-013). |
| "Landmark correction is not available in the installed engine yet …" | The installed engine is older than the project folder and has no `recompute` method. | Update the engine (`scripts/install_engine.sh`). Your corrections are saved in `overrides.json` and can then be recomputed. |
| "The engine rejected the correction: …" | A moved point fails the plausibility checks (outside the photo, wrong left/right or top-to-bottom order, eye spacing changed by more than 2×, moved further than one eye spacing), or the input is a profile photo or was excluded. | Move the point back onto the face, or **Reset Corrections**. Retake the photo if the detection is badly wrong. |
| Settings shows an orange network warning | `sandbox-exec` is missing, or the start-up probe did not confirm that network access is denied. | The engine's web traffic is still redirected to a closed port. Click **Restart**; if the warning stays, see [PRIVACY.md](PRIVACY.md) section 2. |
| "HEIC" photo rejected or self-test `heic_support` FAIL | `pillow-heif` is missing from the venv. | Re-run the installer (`--force` if needed). |
| Video rejected (`video_decode_failed`) | OpenCV could not decode the clip. The engine falls back to the `ffmpeg` command-line tool only if it is installed. | Re-export the clip as H.264 MP4/MOV, or install `ffmpeg` (for example `brew install ffmpeg`). |
| An image of a simulation is refused (`simulated_image`) | By design: simulations are never analysed as real photos. | Use the original photo. |
| Library is empty or out of date | `index.json` is only a cache. | **Settings → Storage → Rebuild Library Index** rebuilds it from the analysis folders. |
| Analyses disappeared after changing the library location | Changing the location does not move existing analyses. | Switch back with **Use Default**, or move the `library/` folder and `index.json` yourself. |
| Export fails with "… export not available" | An older engine without `aesthetica.report.export`. | Update the engine. JSON export also has an app-side fallback. |
