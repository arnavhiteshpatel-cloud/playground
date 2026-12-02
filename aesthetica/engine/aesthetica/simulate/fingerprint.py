"""Robust recognition of Aesthetica simulations (adversarial audit B-03): re-encoded, resized, screenshotted or
cropped copies of a simulation must still be refused as analysis input.

Three independent checks (``check(path)``; ``is_simulation(path)`` = any of them):
1. **PNG metadata / folder** - ``Aesthetica-Simulation=true`` text chunk, or a file inside a ``simulations/`` folder.
2. **Visible badge** - normalised cross-correlation of the "SIMULATION" badge template (dark plate, orange bar,
   white text, the exact style ``label.draw_badge`` paints) in the four corner zones over the scales the badge can
   have (its size is proportional to the image's short side x ``label_scale``), after normalising the image to a
   512-px short side. Survives JPEG, resizing and screenshots that keep the corner; not crops that cut it off.
3. **Perceptual-hash registry** - every image written by ``simulate`` is registered (hashes only, no pixels) in
   ``<analysis_dir>/simulations/registry.json`` (deleted together with the analysis) and the analysis folder is
   listed in ``<app-support>/simulation_index.json`` (paths only). Per image: 64-bit DCT pHash of the full frame and
   of 26 sub-windows (85 % and 70 % crops on a 3x3 offset grid, one-sided 88 %/78 % crops: crop-robust), plus an *edit signature*: a 256-bit DCT
   hash and a 4x4 OKLab chroma code of the edited region, for the simulation AND for the original photo. A query
   matches when one of its windows is within the calibrated Hamming radius of a registered window AND its edited
   region is closer to the simulation's than to the original's signature - so the untouched original photo (whose
   global hash is nearly identical) is never refused. Edits too subtle to separate (signatures of simulation and
   original nearly equal) are left to checks 1-2.
App-support folder: $AESTHETICA_APP_SUPPORT, else ~/Library/Application Support/Aesthetica (macOS) or
~/.local/share/Aesthetica. Extra registry roots for development: $AESTHETICA_SIM_REGISTRY_DIRS (os.pathsep list).
Thresholds and measured detection / false-positive rates: research/simulation/BENCHMARK.md section 13.
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

REGISTRY_FILE = "registry.json"
INDEX_FILE = "simulation_index.json"
WINDOWS = ([(0.0, 0.0, 1.0, 1.0)]
           + [(ox, oy, ox + s, oy + s) for s in (0.85, 0.7) for oy in np.linspace(0, 1 - s, 3)
              for ox in np.linspace(0, 1 - s, 3)]
           # one-sided crops (e.g. the badge band or a side cut off)
           + [w for f in (0.88, 0.78) for w in ((0, 0, 1, f), (0, 1 - f, 1, 1), (0, 0, f, 1), (1 - f, 0, 1, 1))])
QUERY_WINDOWS = [(0.0, 0.0, 1.0, 1.0), (0.075, 0.075, 0.925, 0.925), (0.15, 0.15, 0.85, 0.85)]
# calibrated (BENCHMARK.md section 13)
HASH_RADIUS = 10          # max Hamming distance (of 64) for a window match
EDIT_MIN_SEPARATION = 0.08  # simulation vs original edit-signature distance needed to decide
EDIT_MARGIN = 0.03        # query must be this much closer to the simulation than to the original ...
EDIT_MAX_DIST = 0.15      # ... and close to the simulation in absolute terms (0.2 let 1/1359 real photos through)
EDIT_MAX_RATIO = 0.5      # ... and relative to its distance from the original
BADGE_THRESHOLD = 0.58    # normalised cross-correlation (real photos <= 0.49, labelled + re-encoded >= 0.64)
BADGE_NORM_SIDE = 512
_LOCK = threading.Lock()


# ------------------------------------------------------------------------------------------------ paths
def app_support_dir() -> Path:
    env = os.environ.get("AESTHETICA_APP_SUPPORT")
    if env:
        return Path(env)
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Aesthetica"
    return Path.home() / ".local" / "share" / "Aesthetica"


def _registry_files(query: Optional[Path] = None) -> list[Path]:
    files: list[Path] = []
    roots = [app_support_dir() / "library"]
    roots += [Path(p) for p in os.environ.get("AESTHETICA_SIM_REGISTRY_DIRS", "").split(os.pathsep) if p]
    for r in roots:
        if r.is_dir():
            files += list(r.glob(f"*/simulations/{REGISTRY_FILE}")) + list(r.glob(f"simulations/{REGISTRY_FILE}"))
    idx = app_support_dir() / INDEX_FILE
    if idx.is_file():
        try:
            for d in json.loads(idx.read_text(encoding="utf-8")).get("analysis_dirs", []):
                f = Path(d) / "simulations" / REGISTRY_FILE
                if f.is_file():
                    files.append(f)
        except Exception:  # noqa: BLE001
            pass
    if query is not None:   # a photo inside an analysis folder: also that analysis' own registry
        for parent in list(query.resolve().parents)[:3]:
            f = parent / "simulations" / REGISTRY_FILE
            if f.is_file():
                files.append(f)
    seen, out = set(), []
    for f in files:
        k = str(f.resolve())
        if k not in seen:
            seen.add(k)
            out.append(f)
    return out


# ------------------------------------------------------------------------------------------------ hashing
def _gray(rgb: np.ndarray) -> np.ndarray:
    import cv2
    return cv2.cvtColor(np.ascontiguousarray(rgb[..., :3]), cv2.COLOR_RGB2GRAY).astype(np.float32)


def _dct_bits(gray: np.ndarray, n: int) -> np.ndarray:
    import cv2
    g = cv2.resize(gray, (4 * n, 4 * n), interpolation=cv2.INTER_AREA)
    d = cv2.dct(g)[:n, :n].ravel()
    return d[1:] > np.median(d[1:])          # DC excluded


def phash64(gray: np.ndarray) -> int:
    bits = _dct_bits(gray, 8)                # 63 bits
    return int("".join("1" if b else "0" for b in bits), 2)


def _crop(a: np.ndarray, box) -> np.ndarray:
    H, W = a.shape[:2]
    x0, y0, x1, y1 = box
    return a[int(round(y0 * H)):max(int(round(y0 * H)) + 1, int(round(y1 * H))),
             int(round(x0 * W)):max(int(round(x0 * W)) + 1, int(round(x1 * W)))]


def window_hashes(rgb: np.ndarray, windows=WINDOWS) -> list[int]:
    g = _gray(rgb)
    return [phash64(_crop(g, w)) for w in windows]


def _chroma_code(rgb: np.ndarray) -> list[int]:
    import cv2
    from .colour import rgb_u8_to_oklab
    small = cv2.resize(np.ascontiguousarray(rgb), (4, 4), interpolation=cv2.INTER_AREA)
    lab = rgb_u8_to_oklab(small)
    q = np.clip(np.round(lab[..., 1:] / 0.004), -63, 63).astype(int)   # coarse 6-bit chroma code
    return q.ravel().tolist()


SIG_N = 8                 # edit-signature DCT size (63 bits): 16x16 was too alignment-sensitive (false positives
                          # on cropped originals), 8x8 separated simulations from originals best (BENCHMARK s.13)


def edit_signature(rgb: np.ndarray, box, gray: Optional[np.ndarray] = None) -> dict:
    """``gray``: optional precomputed ``_gray(rgb)`` (identical result; the registry check evaluates ~34 boxes per
    candidate on the same query image)."""
    reg = _crop(rgb, box)
    bits = _dct_bits(_crop(gray, box) if gray is not None else _gray(reg), SIG_N)
    return {"h": int("".join("1" if b else "0" for b in bits), 2), "c": _chroma_code(reg)}


def _sig_dist(a: dict, b: dict) -> float:
    ham = bin(int(a["h"]) ^ int(b["h"])).count("1") / float(SIG_N * SIG_N - 1)
    col = float(np.mean(np.abs(np.asarray(a["c"]) - np.asarray(b["c"])))) * 0.004
    return ham + 2.0 * col


def edit_box(mask: np.ndarray) -> tuple:
    H, W = mask.shape
    ys, xs = np.nonzero(mask > 0.05)
    if len(ys) == 0:
        return (0.25, 0.25, 0.75, 0.75)
    x0, x1, y0, y1 = xs.min() / W, (xs.max() + 1) / W, ys.min() / H, (ys.max() + 1) / H
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = max(x1 - x0, 0.15) * 1.1, max(y1 - y0, 0.15) * 1.1
    return (max(0.0, cx - w / 2), max(0.0, cy - h / 2), min(1.0, cx + w / 2), min(1.0, cy + h / 2))


# ------------------------------------------------------------------------------------------------ registry
def register(analysis_dir: Path, file_name: str, kind: str, sim_rgb: np.ndarray, orig_rgb: np.ndarray,
             edit_mask: np.ndarray, layout: str = "single") -> None:
    """Record the hashes of a written simulation image. ``layout='compare'``: sim_rgb is ORIGINAL|SIMULATION side
    by side (edit box mapped into the right half; the left half's signature is the original)."""
    analysis_dir = Path(analysis_dir)
    box = edit_box(edit_mask)
    if layout == "compare":
        H, Wt = sim_rgb.shape[:2]
        Wh = orig_rgb.shape[1]
        off = (Wt - Wh) / Wt
        sbox = (off + box[0] * Wh / Wt, box[1], off + box[2] * Wh / Wt, box[3])
        orig_full = sim_rgb.copy()
        orig_full[:, Wt - Wh:] = orig_rgb              # what the compare image looks like with no edit
        sig_o = edit_signature(orig_full, sbox)
    else:
        sbox = box
        sig_o = edit_signature(orig_rgb, box)
    entry = {"file": file_name, "kind": kind, "size": [int(sim_rgb.shape[1]), int(sim_rgb.shape[0])],
             "windows": [[*map(float, w), format(h, "x")] for w, h in zip(WINDOWS, window_hashes(sim_rgb))],
             "edit_box": [float(v) for v in sbox], "sig_sim": _enc(edit_signature(sim_rgb, sbox)),
             "sig_orig": _enc(sig_o)}
    f = analysis_dir / "simulations" / REGISTRY_FILE
    with _LOCK:
        data = {"version": 1, "entries": []}
        if f.is_file():
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                pass
        data["entries"] = [e for e in data.get("entries", []) if e.get("file") != file_name] + [entry]
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, f)
        _add_to_index(analysis_dir)


def _enc(sig: dict) -> dict:
    return {"h": format(int(sig["h"]), "x"), "c": sig["c"]}


def _dec(sig: dict) -> dict:
    return {"h": int(sig["h"], 16), "c": sig["c"]}


def _add_to_index(analysis_dir: Path) -> None:
    try:
        base = app_support_dir()
        lib = (base / "library").resolve()
        ad = analysis_dir.resolve()
        if lib in ad.parents:          # library analyses are found by globbing; no index entry needed
            return
        base.mkdir(parents=True, exist_ok=True)
        idx = base / INDEX_FILE
        data = {"analysis_dirs": []}
        if idx.is_file():
            data = json.loads(idx.read_text(encoding="utf-8"))
        dirs = [d for d in data.get("analysis_dirs", []) if Path(d).is_dir()]   # prune deleted analyses
        if str(ad) not in dirs:
            dirs.append(str(ad))
        tmp = idx.with_name(idx.name + ".tmp")
        tmp.write_text(json.dumps({"analysis_dirs": dirs}), encoding="utf-8")
        os.replace(tmp, idx)
    except Exception:  # noqa: BLE001 - the per-analysis registry is still written
        pass


def _load_entries(files: Iterable[Path]) -> list[dict]:
    out = []
    for f in files:
        try:
            out += json.loads(f.read_text(encoding="utf-8")).get("entries", [])
        except Exception:  # noqa: BLE001
            continue
    return out


def _decide(rgb: np.ndarray, e: dict, w, qw, gray: Optional[np.ndarray] = None) -> dict:
    """Stage 2 for one registry entry matched through stored window ``w`` <-> query window ``qw``: map the edited
    region into the query, refine the alignment (scale +-6 %, shift +-3 %, coarse-to-fine) and compare the query's
    edit signature with the simulation's and the original's."""
    sim_sig, orig_sig = _dec(e["sig_sim"]), _dec(e["sig_orig"])
    sep = _sig_dist(sim_sig, orig_sig)
    res = {"file": e["file"], "kind": e["kind"], "separation": round(sep, 4)}
    if sep < EDIT_MIN_SEPARATION:
        res.update({"decided": False, "match": False, "reason": "edit too subtle to separate from the original"})
        return res
    ex0, ey0, ex1, ey1 = e["edit_box"]
    sx, sy = (qw[2] - qw[0]) / (w[2] - w[0]), (qw[3] - qw[1]) / (w[3] - w[1])
    base = np.array([qw[0] + (ex0 - w[0]) * sx, qw[1] + (ey0 - w[1]) * sy, qw[0] + (ex1 - w[0]) * sx,
                     qw[1] + (ey1 - w[1]) * sy])

    def evaluate(box):
        b = np.clip(box, 0, 1)
        if (b[2] - b[0]) < 0.05 or (b[3] - b[1]) < 0.05:
            return None
        q = edit_signature(rgb, tuple(b), gray)
        return _sig_dist(q, sim_sig), _sig_dist(q, orig_sig)

    def variants(center_box, ds, dt):
        cx, cy = (center_box[0] + center_box[2]) / 2, (center_box[1] + center_box[3]) / 2
        hw, hh = (center_box[2] - center_box[0]) / 2, (center_box[3] - center_box[1]) / 2
        for k in ds:
            for tx in dt:
                for ty in dt:
                    yield np.array([cx + tx * hw * 2 - hw * k, cy + ty * hh * 2 - hh * k,
                                    cx + tx * hw * 2 + hw * k, cy + ty * hh * 2 + hh * k])
    best = None
    for box in variants(base, (0.88, 0.94, 1.0, 1.06, 1.12), (-0.05, -0.025, 0.0, 0.025, 0.05)):
        r = evaluate(box)
        if r is not None and (best is None or min(r) < min(best[0])):
            best = (r, box)
    if best is None:
        res.update({"decided": False, "match": False, "reason": "edited region cropped away"})
        return res
    for box in variants(best[1], (0.97, 1.0, 1.03), (-0.012, 0.0, 0.012)):
        r = evaluate(box)
        if r is not None and min(r) < min(best[0]):
            best = (r, box)
    ds, do = best[0]
    match = ds + EDIT_MARGIN < do and ds <= EDIT_MAX_DIST and ds <= EDIT_MAX_RATIO * do
    res.update({"d_sim": round(ds, 4), "d_orig": round(do, 4), "decided": True, "match": bool(match)})
    return res


def hash_match(rgb: np.ndarray, entries: list[dict], max_candidates: int = 12) -> Optional[dict]:
    """Registry check of an image: all registered images with a window within HASH_RADIUS are candidates (several
    simulations of the same photo share near-identical global hashes); each is verified on its edited region.
    Returns the first matching candidate, else the closest non-matching one (or None)."""
    if not entries:
        return None
    qh = window_hashes(rgb, QUERY_WINDOWS)
    cands = []
    for e in entries:
        bestd = None
        for wx0, wy0, wx1, wy1, hx in e["windows"]:
            h = int(hx, 16)
            for qi, q in enumerate(qh):
                d = bin(h ^ q).count("1")
                if d <= HASH_RADIUS and (bestd is None or d < bestd[0]):
                    bestd = (d, (wx0, wy0, wx1, wy1), QUERY_WINDOWS[qi])
        if bestd is not None:
            cands.append((bestd[0], e, bestd[1], bestd[2]))
    if not cands:
        return None
    cands.sort(key=lambda c: c[0])
    first = None
    gray = _gray(rgb)                        # once per query instead of once per evaluated box (identical values)
    for d, e, w, qw in cands[:max_candidates]:
        r = _decide(rgb, e, w, qw, gray)
        r["hamming"] = d
        r["n_candidates"] = len(cands)
        if r.get("match"):
            return r
        first = first or r
    return first


# ------------------------------------------------------------------------------------------------ badge
_TEMPLATES: dict[int, np.ndarray] = {}


def _template(base: int) -> np.ndarray:
    """Greyscale template of the badge's top band (orange bar + 'SIMULATION') for a given badge size. Rendered at
    3x and area-downsampled, like a badge in a photo that was downscaled after labelling."""
    if base in _TEMPLATES:
        return _TEMPLATES[base]
    import cv2
    big = _template_native(3 * base)
    t = cv2.resize(big, (max(1, round(big.shape[1] / 3)), max(1, round(big.shape[0] / 3))),
                   interpolation=cv2.INTER_AREA)
    _TEMPLATES[base] = t
    return t


def _templates(base: int) -> list[np.ndarray]:
    key = -base
    if key not in _TEMPLATES:
        _TEMPLATES[key] = _template_native(base)
    return [_TEMPLATES[key], _template(base)] if base < 24 else [_TEMPLATES[key]]


def _template_native(base: int) -> np.ndarray:
    from PIL import Image, ImageDraw
    from .label import BADGE_TEXT, _font
    f = _font(base)
    d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    x0b, y0b, x1b, y1b = d.textbbox((0, 0), BADGE_TEXT, font=f)
    tw, th = x1b - x0b, y1b - y0b
    pad = int(base * 0.45)
    bw = tw + 2 * pad + int(base * 0.25)
    bh = th + 2 * pad
    im = Image.new("RGBA", (bw, bh), (110, 110, 110, 255))
    ov = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    o = ImageDraw.Draw(ov)
    o.rounded_rectangle([0, 0, bw, bh + int(base * 0.6)], radius=int(base * 0.3), fill=(20, 20, 24, 200))
    o.rectangle([0, int(base * 0.3), int(base * 0.18), bh], fill=(255, 149, 0, 255))
    o.text((pad + int(base * 0.25), pad - y0b), BADGE_TEXT, font=f, fill=(255, 255, 255, 255))
    return np.asarray(Image.alpha_composite(im, ov).convert("L"), np.float32)


def detect_badge(rgb: np.ndarray) -> dict:
    """Best normalised cross-correlation of the badge template in the four corner zones."""
    import cv2
    g = _gray(rgb)
    H, W = g.shape
    k = BADGE_NORM_SIDE / min(H, W)
    g = cv2.resize(g, (max(1, round(W * k)), max(1, round(H * k))),
                   interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
    h, w = g.shape
    short = min(h, w)
    # badge size is 0.036 x short side x label_scale (0.5-2.5), floored at 14 px when drawn; screenshots may show
    # the image smaller than the capture -> geometric ladder of sizes from 7 px to short/11
    bases = sorted({int(round(7 * 1.06 ** i)) for i in range(80) if 7 * 1.06 ** i <= short / 8})
    best = {"score": -1.0, "corner": None, "base": None}
    zones = {"top_left": (0, 0, 0.85, 0.35), "top_right": (0.15, 0, 1, 0.35), "bottom_left": (0, 0.65, 0.85, 1),
             "bottom_right": (0.15, 0.65, 1, 1)}
    for name, (zx0, zy0, zx1, zy1) in zones.items():
        z = g[int(zy0 * h):int(zy1 * h), int(zx0 * w):int(zx1 * w)]
        for b in bases:
            for t in _templates(b):
                if t.shape[0] >= z.shape[0] or t.shape[1] >= z.shape[1]:
                    continue
                r = cv2.matchTemplate(z, t, cv2.TM_CCOEFF_NORMED)
                sc = float(r.max())
                if sc > best["score"]:
                    best = {"score": sc, "corner": name, "base": b}
            if best["score"] >= 0.8:            # unambiguous: stop early
                break
        if best["score"] >= 0.8:
            break
    best["found"] = best["score"] >= BADGE_THRESHOLD
    best["score"] = round(best["score"], 4)
    return best


# ------------------------------------------------------------------------------------------------ entry points
def _load_rgb(path: Path) -> Optional[np.ndarray]:
    from PIL import Image, ImageOps
    try:
        with Image.open(path) as im:
            im.draft("RGB", (1024, 1024))            # fast JPEG DCT-domain downscale
            im = ImageOps.exif_transpose(im)
            im = im.convert("RGB")
            if max(im.size) > 2048:
                im.thumbnail((2048, 2048))
            return np.asarray(im)
    except Exception:  # noqa: BLE001
        return None


def check(path, rgb: Optional[np.ndarray] = None, use_registry: bool = True) -> dict:
    """All checks with reasons: {"is_simulation", "reasons": [...], "badge": {...}, "registry": {...}}."""
    from .label import SIM_KEY, read_metadata
    p = Path(path)
    out: dict = {"is_simulation": False, "reasons": []}
    if p.parent.name == "simulations":
        out["reasons"].append("simulations_folder")
    if read_metadata(p).get(SIM_KEY, "").lower() == "true":
        out["reasons"].append("png_metadata")
    if rgb is None:
        rgb = _load_rgb(p)
    if rgb is not None:
        b = detect_badge(rgb)
        out["badge"] = b
        if b["found"]:
            out["reasons"].append("visible_badge")
        if use_registry:
            m = hash_match(rgb, _load_entries(_registry_files(p)))
            out["registry"] = m
            if m and m.get("match"):
                out["reasons"].append("registry_match")
    out["is_simulation"] = bool(out["reasons"])
    return out


def is_simulation(path) -> bool:
    try:
        return check(path)["is_simulation"]
    except Exception:  # noqa: BLE001 - never block analysis because of a checker crash
        from .label import is_simulation_metadata
        return is_simulation_metadata(path)
