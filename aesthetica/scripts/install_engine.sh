#!/usr/bin/env bash
# Aesthetica — install or repair the local analysis engine.
#
# Idempotent: safe to run repeatedly; unchanged parts are skipped.
#   1. find (or provision) Python 3.10–3.12   (prefers `uv`, then Homebrew/system python, else instructions)
#   2. create/repair the venv                 ~/Library/Application Support/Aesthetica/engine/venv
#   3. pip install the engine package          (engine/ ; re-installed only when its sources change)
#   4. copy registries + knowledge base        engine/registry, engine/research, engine/knowledge
#   5. fetch models from registry/models.yaml  with SHA-256 verification (local copies reused)
#   6. smoke-test `import aesthetica`
#
# This is the ONLY step of Aesthetica that uses the network (pip + model downloads).
# Works from the repository (scripts/install_engine.sh) and from the app bundle
# (Aesthetica.app/Contents/Resources/scripts/install_engine.sh).
#
# Environment:
#   AESTHETICA_HOME          override the data root (default: ~/Library/Application Support/Aesthetica)
#   AESTHETICA_SOURCE_ROOT   override where engine/, registry/, research/ are read from
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: install_engine.sh [options]
  --python PATH        use this Python interpreter (3.10–3.12)
  --dev                editable install with dev extras (pytest) — for development/CI
  --force              recreate the virtual environment from scratch
  --skip-models        do not download/verify model files
  --models-from DIR    copy model files from DIR instead of downloading (still SHA-256 verified)
  --allow-unverified   accept model entries that have no sha256 in models.yaml (NOT recommended)
  --selftest           run `python -m aesthetica selftest` at the end
  --check              only report the installation status; change nothing
  -h, --help           show this help
EOF
}

PYTHON_OVERRIDE=""
DEV=0
FORCE=0
SKIP_MODELS=0
MODELS_FROM=""
ALLOW_UNVERIFIED=0
SELFTEST=0
CHECK_ONLY=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --python) PYTHON_OVERRIDE="${2:?--python needs a path}"; shift 2 ;;
    --dev) DEV=1; shift ;;
    --force) FORCE=1; shift ;;
    --skip-models) SKIP_MODELS=1; shift ;;
    --models-from) MODELS_FROM="${2:?--models-from needs a directory}"; shift 2 ;;
    --allow-unverified) ALLOW_UNVERIFIED=1; shift ;;
    --selftest) SELFTEST=1; shift ;;
    --check) CHECK_ONLY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

log()  { printf '==> %s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }
die()  { printf 'error: %s\n' "$*" >&2; exit 1; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_ROOT="${AESTHETICA_SOURCE_ROOT:-$(cd "$SCRIPT_DIR/.." && pwd)}"
[[ -f "$SRC_ROOT/engine/pyproject.toml" ]] || die "engine sources not found under $SRC_ROOT/engine (set AESTHETICA_SOURCE_ROOT)"

if [[ -n "${AESTHETICA_HOME:-}" ]]; then
  HOME_DIR="$AESTHETICA_HOME"
elif [[ "$(uname -s)" == "Darwin" ]]; then
  HOME_DIR="$HOME/Library/Application Support/Aesthetica"
else
  HOME_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/Aesthetica"
fi
ENGINE_DIR="$HOME_DIR/engine"
VENV="$ENGINE_DIR/venv"
VPY="$VENV/bin/python"
MODELS_DIR="$ENGINE_DIR/models"
REGISTRY_DIR="$ENGINE_DIR/registry"
KNOWLEDGE_DIR="$ENGINE_DIR/knowledge"
STAMP="$ENGINE_DIR/.engine_source.sha256"

# Knowledge base location differs between the repository and the app bundle.
if [[ -d "$SRC_ROOT/KnowledgeMarkdown" ]]; then KNOWLEDGE_SRC="$SRC_ROOT/KnowledgeMarkdown"
elif [[ -d "$SRC_ROOT/Knowledge/research" ]]; then KNOWLEDGE_SRC="$SRC_ROOT/Knowledge"
else KNOWLEDGE_SRC="$SRC_ROOT"; fi

sha256_of() {
  if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}'
  else sha256sum "$1" | awk '{print $1}'; fi
}

python_ok() {  # $1 = interpreter; succeeds if 3.10 <= version < 3.13
  "$1" -c 'import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,12) else 1)' >/dev/null 2>&1
}

# ---------------------------------------------------------------- status-only mode
if [[ $CHECK_ONLY -eq 1 ]]; then
  echo "Data root:   $HOME_DIR"
  if [[ -x "$VPY" ]] && "$VPY" -c 'import aesthetica' >/dev/null 2>&1; then
    echo "Engine:      installed ($("$VPY" -c 'import aesthetica; print(aesthetica.__version__)' 2>/dev/null))"
  else
    echo "Engine:      NOT installed"; exit 1
  fi
  [[ -d "$REGISTRY_DIR" ]] && echo "Registry:    present" || echo "Registry:    missing"
  [[ -f "$ENGINE_DIR/install_manifest.json" ]] && echo "Manifest:    $ENGINE_DIR/install_manifest.json"
  exit 0
fi

mkdir -p "$ENGINE_DIR" "$MODELS_DIR"

# ---------------------------------------------------------------- 1. Python
USE_UV=0
PY=""
if [[ -n "$PYTHON_OVERRIDE" ]]; then
  python_ok "$PYTHON_OVERRIDE" || die "$PYTHON_OVERRIDE is not Python 3.10–3.12"
  PY="$PYTHON_OVERRIDE"
elif [[ -x "$VPY" ]] && python_ok "$VPY" && [[ $FORCE -eq 0 ]]; then
  PY="$VPY"   # existing healthy venv; no base interpreter needed
elif command -v uv >/dev/null 2>&1; then
  USE_UV=1
  log "Using uv to provide Python 3.12"
  uv python install 3.12 >/dev/null
  PY="$(uv python find 3.12)"
else
  for cand in python3.12 python3.11 python3.10 \
              /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.11 /opt/homebrew/bin/python3.10 \
              /usr/local/bin/python3.12 /usr/local/bin/python3.11 /usr/local/bin/python3.10 \
              /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
              /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 \
              python3; do
    if command -v "$cand" >/dev/null 2>&1 && python_ok "$(command -v "$cand")"; then
      PY="$(command -v "$cand")"; break
    fi
  done
fi
if [[ -z "$PY" ]]; then
  cat >&2 <<'EOF'
error: no suitable Python (3.10–3.12) was found.

Install one of these, then run this script again:
  • uv (recommended):   curl -LsSf https://astral.sh/uv/install.sh | sh
  • Homebrew:           brew install python@3.12
  • python.org:         https://www.python.org/downloads/macos/  (3.12.x, universal2 installer)
EOF
  exit 1
fi
log "Python: $PY ($("$PY" -c 'import platform; print(platform.python_version())'))"

# ---------------------------------------------------------------- 2. venv
if [[ $FORCE -eq 1 && -d "$VENV" ]]; then
  log "Removing existing virtual environment (--force)"
  rm -rf "$VENV"; rm -f "$STAMP"
fi
if [[ -x "$VPY" ]] && ! python_ok "$VPY"; then
  warn "existing venv is broken or has an unsupported Python; recreating"
  rm -rf "$VENV"; rm -f "$STAMP"
fi
if [[ ! -x "$VPY" ]]; then
  log "Creating virtual environment at $VENV"
  if [[ $USE_UV -eq 1 ]]; then uv venv --python "$PY" "$VENV" >/dev/null
  else "$PY" -m venv "$VENV"; fi
fi

pip_install() {
  if [[ $USE_UV -eq 1 ]]; then uv pip install --python "$VPY" "$@"
  else "$VPY" -m pip install --disable-pip-version-check "$@"; fi
}
if [[ $USE_UV -eq 0 ]] && ! "$VPY" -m pip --version >/dev/null 2>&1; then
  "$VPY" -m ensurepip --upgrade >/dev/null
fi

# ---------------------------------------------------------------- 3. engine package
SRC_HASH="$(cd "$SRC_ROOT/engine" && find . -type f \( -name '*.py' -o -name 'pyproject.toml' -o -name '*.cfg' \) \
            -not -path '*/__pycache__/*' -not -path '*.egg-info*' | LC_ALL=C sort | while read -r f; do
              printf '%s  %s\n' "$(sha256_of "$f")" "$f"; done | { shasum -a 256 2>/dev/null || sha256sum; } | awk '{print $1}')"
SRC_HASH="$SRC_HASH dev=$DEV"
if [[ -f "$STAMP" && "$(cat "$STAMP")" == "$SRC_HASH" ]] && "$VPY" -c 'import aesthetica' >/dev/null 2>&1; then
  log "Engine package is up to date"
else
  log "Installing engine package (this downloads dependencies once)"
  if [[ $USE_UV -eq 0 ]]; then "$VPY" -m pip install --disable-pip-version-check --upgrade pip >/dev/null; fi
  if [[ $DEV -eq 1 ]]; then pip_install -e "$SRC_ROOT/engine[dev]"
  else pip_install --upgrade "$SRC_ROOT/engine"; fi
  printf '%s' "$SRC_HASH" > "$STAMP"
fi

# ---------------------------------------------------------------- 4. registries & knowledge
replace_dir() {  # $1 = src, $2 = dst  (copy to temp, then swap)
  local src="$1" dst="$2"
  rm -rf "$dst.tmp"; mkdir -p "$(dirname "$dst")"
  cp -R "$src" "$dst.tmp"
  find "$dst.tmp" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
  rm -rf "$dst"; mv "$dst.tmp" "$dst"
}
if [[ -d "$SRC_ROOT/registry" ]]; then
  log "Copying registries"
  replace_dir "$SRC_ROOT/registry" "$REGISTRY_DIR"
  # JSON copies for the app (Swift has no YAML parser): definitions, formulas, landmark constructions.
  "$VPY" - "$REGISTRY_DIR" <<'PYEOF' || warn "could not export registry JSON (the app will show fewer measurement details)"
import json, pathlib, sys, yaml
reg = pathlib.Path(sys.argv[1]); out = reg / "json"; out.mkdir(exist_ok=True)
for f in sorted(reg.glob("*.y*ml")):
    try:
        data = yaml.safe_load(f.read_text(encoding="utf-8"))
        (out / (f.stem + ".json")).write_text(json.dumps(data, default=str, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print(f"warning: {f.name}: {exc}", file=sys.stderr)
PYEOF
else
  warn "no registry/ folder in $SRC_ROOT"
fi

# Engine data files (yaml/json) under research/ keep the repository layout (AESTHETICA_ROOT=engine dir).
# Markdown articles go to knowledge/ for the app's Encyclopedia. Raw caches and agent logs are excluded.
copy_tree_filtered() {  # $1 = src root, $2 = dst root, $3.. = name patterns
  local src="$1" dst="$2"; shift 2
  [[ -d "$src" ]] || return 0
  local expr=() first=1
  for pat in "$@"; do
    if [[ $first -eq 1 ]]; then expr+=( -name "$pat" ); first=0; else expr+=( -o -name "$pat" ); fi
  done
  (cd "$src" && find . -type f \( "${expr[@]}" \) -not -path '*/_*' -not -path '*/raw/*' \
      -not -name 'PROGRESS.md' -not -name '_notes.md' -print) | while IFS= read -r rel; do
    mkdir -p "$dst/$(dirname "$rel")"
    cp "$src/$rel" "$dst/$rel"
  done
}
log "Copying knowledge base"
rm -rf "$KNOWLEDGE_DIR.tmp" "$ENGINE_DIR/research.tmp"
copy_tree_filtered "$KNOWLEDGE_SRC/research" "$KNOWLEDGE_DIR.tmp/research" '*.md'
copy_tree_filtered "$KNOWLEDGE_SRC/docs" "$KNOWLEDGE_DIR.tmp/docs" '*.md'
copy_tree_filtered "$KNOWLEDGE_SRC/research" "$ENGINE_DIR/research.tmp" '*.yaml' '*.yml' '*.json'
mkdir -p "$KNOWLEDGE_DIR.tmp" "$ENGINE_DIR/research.tmp"
# Prebuilt encyclopedia (index.json, search_index.json, sources.json) for the app and report citations.
for KSRC in "$SRC_ROOT/knowledge" "$KNOWLEDGE_SRC/knowledge"; do
  if [[ -f "$KSRC/index.json" ]]; then cp "$KSRC"/*.json "$KNOWLEDGE_DIR.tmp/"; break; fi
done
rm -rf "$KNOWLEDGE_DIR" "$ENGINE_DIR/research"
mv "$KNOWLEDGE_DIR.tmp" "$KNOWLEDGE_DIR"
mv "$ENGINE_DIR/research.tmp" "$ENGINE_DIR/research"
# Simulation capabilities snapshot for the app (Style Lab fallback when the engine is busy/unavailable).
"$VPY" -c 'import json, sys; from aesthetica.simulate import capabilities; json.dump(capabilities(), sys.stdout)' \
  > "$ENGINE_DIR/simulate_capabilities.json" 2>/dev/null || rm -f "$ENGINE_DIR/simulate_capabilities.json"

# ---------------------------------------------------------------- 5. models
MODEL_STATUS="skipped"
if [[ $SKIP_MODELS -eq 1 ]]; then
  log "Skipping models (--skip-models)"
elif [[ ! -f "$SRC_ROOT/registry/models.yaml" ]]; then
  warn "registry/models.yaml not found — no models fetched. Re-run this script once the model registry exists."
  MODEL_STATUS="no_registry"
else
  log "Fetching / verifying models listed in registry/models.yaml"
  LOCAL_MODELS="${MODELS_FROM:-$SRC_ROOT/models}"
  set +e
  "$VPY" - "$SRC_ROOT/registry/models.yaml" "$MODELS_DIR" "$LOCAL_MODELS" "$ALLOW_UNVERIFIED" <<'PYEOF'
import hashlib, json, os, shutil, subprocess, sys, tempfile, time, urllib.request

registry_path, models_dir, local_dir, allow_unverified = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "1"
try:
    import yaml
except ImportError:
    print("error: PyYAML is not installed in the engine venv", file=sys.stderr); sys.exit(3)

with open(registry_path, "r", encoding="utf-8") as f:
    doc = yaml.safe_load(f) or {}

def entries(d):
    """Accept {models: [..]}, {models: {id: {..}}}, a bare list, or {id: {..}} with url fields."""
    m = d.get("models", d) if isinstance(d, dict) else d
    if isinstance(m, dict):
        out = []
        for k, v in m.items():
            if isinstance(v, dict):
                v = dict(v); v.setdefault("id", k); out.append(v)
        return out
    return [e for e in (m or []) if isinstance(e, dict)]

def first(e, *keys):
    for k in keys:
        v = e.get(k)
        if isinstance(v, (str, int, float)) and str(v).strip():
            return str(v).strip()
        if isinstance(v, list) and v and isinstance(v[0], str):
            return v[0]
        if isinstance(v, dict):  # e.g. download: {url, sha256}
            for kk in ("url", "href", "sha256", "path", "file"):
                if kk in v and isinstance(v[kk], str):
                    return v[kk]
    return None

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def download(url, dst):
    tmp = dst + ".part"
    if shutil.which("curl"):
        r = subprocess.run(["curl", "-fsSL", "--retry", "3", "--connect-timeout", "20", "-o", tmp, url])
        if r.returncode == 0:
            os.replace(tmp, dst); return
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as resp, open(tmp, "wb") as out:
                shutil.copyfileobj(resp, out)
            os.replace(tmp, dst); return
        except Exception as exc:  # noqa: BLE001
            err = exc; time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"download failed: {err}")

def urls_of(e):
    out = []
    for k in ("url", "source_url", "download_url", "urls", "download", "href", "source_url_alt", "url_alt", "mirror_url"):
        v = e.get(k)
        vals = v if isinstance(v, list) else [v]
        for x in vals:
            if isinstance(x, dict):
                x = x.get("url") or x.get("href")
            if isinstance(x, str) and x.startswith(("https://", "http://")) and x not in out:
                out.append(x)
    return out

def is_required(e):
    if "required" in e:
        return str(e["required"]).lower() not in ("false", "0", "no")
    if "optional" in e:
        return str(e["optional"]).lower() in ("false", "0", "no")
    if "recommended" in e:
        return str(e["recommended"]).lower() in ("true", "1", "yes")
    return True

report, failed, seen = [], 0, set()
for e in entries(doc):
    mid = first(e, "id", "name") or "?"
    urls = urls_of(e)
    expected = first(e, "sha256", "sha_256", "sha256sum", "checksum")
    if expected and expected.lower().startswith("sha256:"):
        expected = expected.split(":", 1)[1]
    expected = expected.lower() if expected else None
    rel = first(e, "file_name", "filename", "file", "local_path", "path", "target")
    required = is_required(e)
    if not rel:
        # Documentation / research-only entries (other runtimes, not shipped): nothing to install.
        report.append({"id": mid, "status": "not_runtime", "reason": "no local file_name"}); continue
    rel = rel.strip()
    if " " in rel or "(" in rel:
        # e.g. "models/x.task (member y.binarypb)": a member inside another file, verified with that file.
        report.append({"id": mid, "status": "bundle_member", "reason": rel}); continue
    rel = rel.lstrip("/").replace("..", "")
    if rel.startswith("models/"):
        rel = rel[len("models/"):]
    if rel in seen:
        report.append({"id": mid, "file": rel, "status": "duplicate"}); continue
    seen.add(rel)
    dst = os.path.join(models_dir, rel)
    os.makedirs(os.path.dirname(dst) or models_dir, exist_ok=True)
    if not expected and not allow_unverified:
        report.append({"id": mid, "file": rel, "status": "refused", "reason": "no sha256 in models.yaml"})
        failed += required; continue
    if os.path.exists(dst) and (not expected or sha256(dst) == expected):
        report.append({"id": mid, "file": rel, "status": "ok"}); continue
    # Reuse a local copy (dev checkout or --models-from) when its hash matches.
    for cand in (os.path.join(local_dir, rel), os.path.join(local_dir, os.path.basename(rel)),
                 os.path.join(local_dir, "models", rel)):
        if os.path.isfile(cand) and (not expected or sha256(cand) == expected):
            shutil.copy2(cand, dst)
            break
    if not (os.path.exists(dst) and (not expected or sha256(dst) == expected)):
        if not urls:
            report.append({"id": mid, "file": rel, "status": "missing", "reason": "no url and no local copy"})
            failed += required; continue
        last_err = None
        for url in urls:
            try:
                download(url, dst)
                if not expected or sha256(dst) == expected:
                    last_err = None; break
                last_err = f"sha256 mismatch from {url}"
                os.remove(dst)
            except Exception as exc:  # noqa: BLE001
                last_err = str(exc)
        if last_err:
            status = "hash_mismatch" if "mismatch" in last_err else "failed"
            report.append({"id": mid, "file": rel, "status": status, "reason": last_err})
            failed += required; continue
    report.append({"id": mid, "file": rel, "status": "ok" if expected else "unverified"})

for r in report:
    if r["status"] in ("not_runtime", "bundle_member", "duplicate"):
        continue  # informational; listed in models_status.json
    print(f"   {r['status']:>13}  {r['id']}  {r.get('file', '')}  {r.get('reason', '')}")
skipped = sum(r["status"] in ("not_runtime", "bundle_member", "duplicate") for r in report)
if skipped:
    print(f"   ({skipped} registry entries are documentation/research-only or bundle members; nothing to download)")
with open(os.path.join(models_dir, "models_status.json"), "w") as f:
    json.dump(report, f, indent=1)
if not report:
    print("   (models.yaml lists no downloadable models)")
sys.exit(1 if failed else 0)
PYEOF
  rc=$?
  set -e
  if [[ $rc -eq 0 ]]; then MODEL_STATUS="ok"; else MODEL_STATUS="incomplete"; warn "some required models are missing or failed verification (see above)"; fi
fi

# ---------------------------------------------------------------- 6. smoke test & manifest
ENGINE_VERSION="$("$VPY" -c 'import aesthetica; print(aesthetica.__version__)')" || die "the engine package does not import"
"$VPY" - "$ENGINE_DIR/install_manifest.json" "$ENGINE_VERSION" "$MODEL_STATUS" "$SRC_ROOT" <<'PYEOF'
import datetime, json, platform, sys
path, version, models, src = sys.argv[1:5]
json.dump({"engine_version": version, "python": platform.python_version(), "machine": platform.machine(),
           "models": models, "source_root": src,
           "installed_at": datetime.datetime.now(datetime.timezone.utc).isoformat()},
          open(path, "w"), indent=1)
PYEOF

if [[ $SELFTEST -eq 1 ]]; then
  log "Running engine selftest"
  AESTHETICA_ROOT="$ENGINE_DIR" AESTHETICA_MODELS="$MODELS_DIR" AESTHETICA_REGISTRY="$REGISTRY_DIR" \
    "$VPY" -m aesthetica selftest
fi

# Apple Silicon acceleration check (D-022): enables Core ML for the appearance model ONLY if, on this machine, it
# reproduces the CPU embeddings/scores (cosine >= 0.999, scores identical to 2 decimals) and is faster. Never fatal.
if [[ "$(uname -s)" == "Darwin" && "$MODEL_STATUS" != "incomplete" ]]; then
  log "Checking Core ML acceleration for the appearance model (keeps CPU if it does not reproduce CPU results)"
  AESTHETICA_ROOT="$ENGINE_DIR" AESTHETICA_MODELS="$MODELS_DIR" AESTHETICA_REGISTRY="$REGISTRY_DIR" \
    "$VPY" -m aesthetica.perf calibrate --write || echo "    (acceleration check skipped/failed - CPU will be used)"
fi

log "Engine $ENGINE_VERSION installed in $ENGINE_DIR (models: $MODEL_STATUS)"
echo "    The app finds it automatically. Python: $VPY"
[[ "$MODEL_STATUS" == "incomplete" ]] && exit 3
exit 0
