#!/usr/bin/env bash
# Aesthetica — build the SwiftUI app with SwiftPM and assemble dist/Aesthetica.app.
#
#   scripts/build_app.sh                 # release build + bundle + ad-hoc codesign + zip
#   CONFIG=debug scripts/build_app.sh    # debug build
#
# Bundle layout:
#   Aesthetica.app/Contents/
#     Info.plist                 (bundle id, NSCameraUsageDescription, LSMinimumSystemVersion 14.0)
#     MacOS/Aesthetica
#     Resources/AppIcon.icns     (if app/Resources/AppIcon.icns or AppIcon.png exists)
#     Resources/engine/          (Python engine sources, installed into a venv by install_engine.sh)
#     Resources/registry/        (methodology registries)
#     Resources/knowledge/       (prebuilt encyclopedia: index.json, search_index.json, sources.json)
#     Resources/KnowledgeMarkdown/ (research/**.md + docs/*.md; fallback Encyclopedia + installer input)
#     Resources/scripts/install_engine.sh
#
# Options (environment):
#   CONFIG=release|debug   SwiftPM configuration (default release)
#   SKIP_BUILD=1           do not run `swift build`; use BINARY=<path> (assembly-only, e.g. on Linux CI)
#   SKIP_SIGN=1            do not codesign
#   NO_ZIP=1               do not create dist/Aesthetica.zip
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_PKG="$ROOT/app"
DIST="${DIST:-$ROOT/dist}"
APP="$DIST/Aesthetica.app"
CONFIG="${CONFIG:-release}"

log() { printf '==> %s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- build
if [[ "${SKIP_BUILD:-0}" != "1" ]]; then
  [[ "$(uname -s)" == "Darwin" ]] || die "building the app requires macOS with Xcode (set SKIP_BUILD=1 BINARY=... to only assemble)"
  log "swift build -c $CONFIG"
  (cd "$APP_PKG" && swift build -c "$CONFIG" --product Aesthetica)
  BIN_DIR="$(cd "$APP_PKG" && swift build -c "$CONFIG" --show-bin-path)"
  BINARY="$BIN_DIR/Aesthetica"
else
  BINARY="${BINARY:?SKIP_BUILD=1 requires BINARY=<path to executable>}"
  BIN_DIR="$(dirname "$BINARY")"
fi
[[ -x "$BINARY" ]] || die "executable not found: $BINARY"

# ---------------------------------------------------------------- assemble
log "Assembling $APP"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BINARY" "$APP/Contents/MacOS/Aesthetica"
cp "$APP_PKG/Sources/AestheticaApp/Info.plist" "$APP/Contents/Info.plist"
printf 'APPL????' > "$APP/Contents/PkgInfo"

# Version from the engine package (single source of truth), if plutil is available.
VERSION="$(sed -n 's/^version *= *"\(.*\)"/\1/p' "$ROOT/engine/pyproject.toml" | head -n1)"
if [[ -n "$VERSION" ]] && [[ "$(uname -s)" == "Darwin" ]] && command -v plutil >/dev/null 2>&1; then
  plutil -replace CFBundleShortVersionString -string "$VERSION" "$APP/Contents/Info.plist"
  plutil -replace CFBundleVersion -string "${BUILD_NUMBER:-$(date +%Y%m%d%H%M)}" "$APP/Contents/Info.plist"
fi

# SwiftPM resource bundles produced for the app (none today; copied for forward compatibility).
shopt -s nullglob
for b in "$BIN_DIR"/*.bundle; do
  case "$(basename "$b")" in *Tests*) continue ;; esac
  cp -R "$b" "$APP/Contents/Resources/"
done
shopt -u nullglob

# Icon (optional).
ICON_SRC="$APP_PKG/Resources"
if [[ -f "$ICON_SRC/AppIcon.icns" ]]; then
  cp "$ICON_SRC/AppIcon.icns" "$APP/Contents/Resources/AppIcon.icns"
elif [[ -f "$ICON_SRC/AppIcon.png" ]] && command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
  ICONSET="$(mktemp -d)/AppIcon.iconset"
  mkdir -p "$ICONSET"
  for s in 16 32 128 256 512; do
    sips -z $s $s "$ICON_SRC/AppIcon.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
    sips -z $((s * 2)) $((s * 2)) "$ICON_SRC/AppIcon.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
  done
  iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/AppIcon.icns"
else
  log "No app icon found (app/Resources/AppIcon.icns or AppIcon.png) — using the default icon"
fi

RES="$APP/Contents/Resources"

# Engine sources and registries (tar keeps permissions; excludes caches and build metadata).
log "Bundling engine sources and registries"
tar -C "$ROOT" --exclude='__pycache__' --exclude='*.egg-info' --exclude='.pytest_cache' --exclude='*.pyc' \
    -cf - engine | tar -C "$RES" -xf -
if [[ -d "$ROOT/registry" ]]; then
  tar -C "$ROOT" -cf - registry | tar -C "$RES" -xf -
else
  mkdir -p "$RES/registry"
fi
# JSON copies of the registries for the app (needs a python3 with PyYAML; optional — the installer
# also exports them next to the installed registry).
for PYCAND in "${AESTHETICA_HOME:-$HOME/Library/Application Support/Aesthetica}/engine/venv/bin/python" python3; do
  if command -v "$PYCAND" >/dev/null 2>&1 && "$PYCAND" -c 'import yaml' >/dev/null 2>&1; then
    "$PYCAND" - "$RES/registry" <<'PYEOF' && log "Exported registry JSON" || true
import json, pathlib, sys, yaml
reg = pathlib.Path(sys.argv[1]); out = reg / "json"; out.mkdir(exist_ok=True)
for f in sorted(reg.glob("*.y*ml")):
    try:
        (out / (f.stem + ".json")).write_text(json.dumps(yaml.safe_load(f.read_text(encoding="utf-8")), default=str), encoding="utf-8")
    except Exception as exc:
        print(f"warning: {f.name}: {exc}", file=sys.stderr)
PYEOF
    break
  fi
done
mkdir -p "$RES/scripts"
cp "$ROOT/scripts/install_engine.sh" "$RES/scripts/install_engine.sh"
chmod +x "$RES/scripts/install_engine.sh"

# Prebuilt knowledge base (scripts/build_knowledge.py → knowledge/index.json, search_index.json, sources.json).
if [[ -f "$ROOT/knowledge/index.json" ]]; then
  mkdir -p "$RES/knowledge"
  cp "$ROOT"/knowledge/*.json "$RES/knowledge/"
  log "Bundled knowledge/ ($(ls "$RES/knowledge" | wc -l | tr -d ' ') files)"
else
  log "knowledge/index.json not found — the Encyclopedia falls back to raw Markdown"
fi

# Simulation capabilities snapshot (fallback for Style Lab when the engine cannot be asked). Needs a
# python with the engine's dependencies; skipped otherwise.
for PYCAND in "${AESTHETICA_HOME:-$HOME/Library/Application Support/Aesthetica}/engine/venv/bin/python" "$ROOT/.venv/bin/python"; do
  if [[ -x "$PYCAND" ]] && PYTHONPATH="$ROOT/engine" "$PYCAND" -c 'import aesthetica.simulate' >/dev/null 2>&1; then
    PYTHONPATH="$ROOT/engine" "$PYCAND" -c 'import json, sys; from aesthetica.simulate import capabilities; json.dump(capabilities(), sys.stdout)' \
      > "$RES/simulate_capabilities.json" 2>/dev/null && log "Exported simulation capabilities" || rm -f "$RES/simulate_capabilities.json"
    break
  fi
done

# Knowledge base: Markdown articles (+ data files the engine reads), excluding raw caches and agent logs.
log "Bundling knowledge base"
copy_filtered() {  # $1 src dir, $2 dst dir, $3.. name patterns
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
mkdir -p "$RES/KnowledgeMarkdown"
copy_filtered "$ROOT/research" "$RES/KnowledgeMarkdown/research" '*.md' '*.yaml' '*.yml' '*.json'
copy_filtered "$ROOT/docs" "$RES/KnowledgeMarkdown/docs" '*.md'
N_ARTICLES="$(find "$RES/KnowledgeMarkdown" -name '*.md' | wc -l | tr -d ' ')"
log "Knowledge base: $N_ARTICLES Markdown files"

# ---------------------------------------------------------------- sign & package
if [[ "${SKIP_SIGN:-0}" != "1" ]]; then
  if command -v codesign >/dev/null 2>&1; then
    log "Ad-hoc code signing"
    codesign --force --deep -s - "$APP"
    codesign --verify --deep --strict "$APP" && log "Signature verified"
  else
    log "codesign not available — bundle left unsigned"
  fi
fi

if [[ "${NO_ZIP:-0}" != "1" ]]; then
  rm -f "$DIST/Aesthetica.zip"
  if command -v ditto >/dev/null 2>&1; then
    ditto -c -k --keepParent "$APP" "$DIST/Aesthetica.zip"
  elif command -v zip >/dev/null 2>&1; then
    (cd "$DIST" && zip -qr Aesthetica.zip Aesthetica.app)
  fi
  [[ -f "$DIST/Aesthetica.zip" ]] && log "Created $DIST/Aesthetica.zip"
fi

log "Done: $APP"
echo "    First launch: right-click → Open (ad-hoc signed). Then Settings → Engine → Install / Repair Engine…"
