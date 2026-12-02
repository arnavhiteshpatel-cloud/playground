"""Development audit of the guidance + recommendation stages (Guidance & Recommendation Engine team).

    python -m aesthetica.recommend.audit run   [--out DIR] [--workers 3] [--limit N]   # run the pipeline, cache results
    python -m aesthetica.recommend.audit report [--out DIR] [--md research/reviews/recommendation_audit_v1.md]

Inputs (DEVELOPMENT data only):
* synthetic dev faces in ``data/dev_faces/`` (StyleGAN2 / text-to-image; no camera ground truth);
* validation-harness DEVELOPMENT renders listed in ``validation/out/datasets/dev/manifest.jsonl`` (never the held-out
  split). Renders carry no EXIF; for the "exif" variants a 35 mm-equivalent focal length equal to the render's true
  effective focal length is written into a COPY of the file (EXIF APP1 spliced into the JPEG without re-encoding, PNG
  eXIf chunk) inside the git-ignored output directory. No dataset image is ever written to a tracked folder.

The cached per-item result JSON is the pipeline's §4 result; guidance and recommendations are recomputed offline from
its ``inputs``/``measurements`` so that the audit always reflects the current code.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Optional

from ..paths import repo_root

DEFAULT_OUT = "validation/out/guidance_recommend_dev"

# experiment -> (identities, max items per identity or None, inject EXIF?)
HARNESS_PLAN = [
    ("distance_fixed_26mm", ("base", "id01", "id02", "id03"), None, True),
    ("distance_fixed_26mm", ("base",), None, False),          # no-EXIF control (direction-only distance guidance)
    ("distance_dolly", ("base",), None, True),
    ("distance_fixed_77mm", ("base",), None, True),
    ("yaw_sweep", ("base", "id01"), None, True),
    ("pitch_sweep", ("base",), None, True),
    ("camera_height", ("base",), None, True),
    ("roll_sweep", ("base",), None, True),
    ("light_azimuth", ("base",), None, True),
    ("light_elevation", ("base",), None, True),
    ("light_hardness", ("base",), None, True),
    ("light_colour_temperature", ("base",), None, True),
    ("occlusion", ("base",), None, True),
    ("blur", ("base",), None, True),
    ("compression", ("base",), None, False),                  # messaging apps strip EXIF; keep the file as delivered
    ("noise_exposure_colour", ("base",), None, True),
    ("resolution", ("base",), None, True),
    ("scenario_selfie_armslength", ("base", "id01", "id02", "id03"), None, True),
    ("scenario_mirror_selfie", ("base", "id01", "id02", "id03"), None, False),
    ("scenario_rear_far", ("base", "id01", "id02", "id03"), None, True),
    ("scenario_portrait_tele", ("base", "id01", "id02", "id03"), None, True),
    ("scenario_webcam", ("base", "id01", "id02", "id03"), None, False),
]


def _exif_bytes(f35: float) -> bytes:
    from PIL import Image
    from PIL.TiffImagePlugin import IFDRational
    ex = Image.Exif()
    ex[0x010F] = "AuditCam"
    ex[0x0110] = "HarnessRender"
    sub = ex.get_ifd(0x8769)
    sub[0xA405] = int(round(f35))
    sub[0x920A] = IFDRational(int(round(f35 * 100 / 7.0)), 100)
    return ex.tobytes()


def _with_exif(src: Path, dst: Path, f35: float) -> Path:
    """Copy src to dst adding an EXIF 35 mm-equivalent focal length without re-encoding pixels."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    eb = _exif_bytes(f35)
    data = src.read_bytes()
    # NOTE: item ids contain dots (e.g. 'dist=0.25'): append the extension, never use with_suffix()
    if data[:2] == b"\xff\xd8":
        seg = b"\xff\xe1" + struct.pack(">H", len(eb) + 2) + eb
        dst = dst.parent / (dst.name + ".jpg")
        dst.write_bytes(data[:2] + seg + data[2:])
    else:
        from PIL import Image
        dst = dst.parent / (dst.name + ".png")
        Image.open(src).save(dst, exif=eb)
    return dst


def collect_items(root: Path, out: Path, limit: Optional[int] = None) -> list[dict]:
    items: list[dict] = []
    # 1) synthetic dev faces
    for p in sorted((root / "data" / "dev_faces").rglob("*.jpg")):
        items.append({"item_id": "devface__" + p.parent.name + "__" + p.stem, "group": "dev_face",
                      "experiment": "dev_face", "condition": p.parent.name, "identity": p.stem, "path": str(p),
                      "exif_f35": None, "truth": {}})
    # 2) harness DEVELOPMENT split
    man = root / "validation" / "out" / "datasets" / "dev" / "manifest.jsonl"
    if man.exists():
        recs = [json.loads(line) for line in man.read_text().splitlines() if line.strip()]
        assert all(r.get("split") == "dev" for r in recs), "audit must only read the DEVELOPMENT split"
        for exp, ids, cap, exif in HARNESS_PLAN:
            for ident in ids:
                sel = [r for r in recs if r["experiment"] == exp and r["identity"] == ident]
                if cap:
                    sel = sel[:cap]
                for r in sel:
                    src = root / "validation" / r["image"]
                    if not src.exists():
                        continue
                    f35 = r.get("f35_effective_image") or r.get("f35_effective_render")
                    iid = r["item_id"] + ("" if exif else "__noexif")
                    path = src
                    if exif and f35:
                        path = _with_exif(src, out / "inputs" / iid, float(f35))
                    lt = (r.get("view") or {}).get("light")
                    items.append({
                        "item_id": iid, "group": "harness", "experiment": exp, "condition": r["condition"],
                        "identity": ident, "path": str(path), "exif_f35": float(f35) if (exif and f35) else None,
                        "truth": {"pose": r.get("pose_rel_deg"),
                                  "distance_m": (r.get("distances") or {}).get("camera_to_nose_tip_m"),
                                  "f35": f35, "light": lt, "ops": r.get("ops"), "params": r.get("params"),
                                  "mirrored": r.get("mirrored")}})
    if limit:
        items = items[:limit]
    return items


def collect_london(root: Path) -> list[dict]:
    """Face Research Lab London set (CC BY 4.0; real adults, studio photos, no EXIF focal length): neutral frontal
    images only. Images are read in place from data/ (git-ignored); nothing is copied to tracked folders."""
    d = root / "data" / "face_research_lab_london" / "images" / "neutral_front"
    return [{"item_id": "london__" + p.stem, "group": "london", "experiment": "london_neutral_front", "condition": "",
             "identity": p.stem.split("_")[0], "path": str(p), "exif_f35": None, "truth": {}}
            for p in sorted(d.glob("*.jpg"))]


def collect_3dsk(root: Path) -> list[dict]:
    """3DSK face set (CC BY 4.0, provenance caveat in registry/datasets.yaml): 100 real adults, frontal neutral studio
    photos, no EXIF. Used ONLY to calibrate structure-key cutpoints (the London set stays the verification set)."""
    d = root / "data" / "3dsk_face_set" / "images"
    return [{"item_id": "3dsk__" + p.parent.name + "__" + p.stem, "group": "3dsk", "experiment": "3dsk_front",
             "condition": p.parent.name, "identity": p.stem, "path": str(p), "exif_f35": None, "truth": {}}
            for p in sorted(d.rglob("*.jpg"))]


def run_london(out: Path, workers: int = 4, tta: int = 4, which: str = "london"):
    items = collect_london(repo_root()) if which == "london" else collect_3dsk(repo_root())
    todo = [(it, str(out), {"tta": tta}) for it in items if not (out / "results" / f"{it['item_id']}.json").exists()]
    print(f"{len(items)} {which} items, {len(todo)} uncached", file=sys.stderr)
    import multiprocessing as mp
    with mp.get_context("spawn").Pool(workers) as pool:
        for i, (iid, st) in enumerate(pool.imap_unordered(_run_one, todo)):
            print(f"[{i + 1}/{len(todo)}] {iid}: {st}", file=sys.stderr)


def _run_one(args):
    item, out = args[0], args[1]
    extra = args[2] if len(args) > 2 else {}
    dst = Path(out) / "results" / f"{item['item_id']}.json"
    if dst.exists():
        return item["item_id"], "cached"
    os.environ.setdefault("GLOG_minloglevel", "3")
    from aesthetica.pipeline import analyze
    from aesthetica.jsonutil import dumps
    t0 = time.time()
    try:
        # single images: the multi-view 3D reconstruction stage is irrelevant here and dominated run time
        res = analyze([item["path"]], {"write_artifacts": False, "reconstruct": False, **extra})
    except Exception as e:  # noqa: BLE001
        res = {"status": "failed", "error": f"{type(e).__name__}: {e}"}
    res["_audit_item"] = item
    res["_audit_seconds"] = round(time.time() - t0, 2)
    # other teams edit the engine while this runs: never cache a result whose upstream stages failed
    broken = [s for s in (res.get("diagnostics") or {}).get("stages", [])
              if s.get("stage") in ("segment", "quality", "measure") and s.get("status") != "ok"]
    if broken:
        dst = Path(out) / "failed" / f"{item['item_id']}.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".tmp")
    tmp.write_text(dumps(res))
    os.replace(tmp, dst)
    return item["item_id"], res.get("status")


def run(out: Path, workers: int = 3, limit: Optional[int] = None, quick: bool = False):
    root = repo_root()
    out.mkdir(parents=True, exist_ok=True)
    items = collect_items(root, out, limit)
    (out / "items.json").write_text(json.dumps(items, indent=1))
    print(f"{len(items)} items", file=sys.stderr)
    # process the most informative uncached items first (the dev container is shared and slow)
    prio = ["distance_fixed_26mm", "distance_dolly", "distance_fixed_77mm", "scenario_selfie_armslength",
            "scenario_rear_far", "scenario_portrait_tele", "scenario_webcam", "scenario_mirror_selfie", "occlusion",
            "light_hardness", "light_elevation", "noise_exposure_colour", "compression", "resolution"]
    items = sorted(items, key=lambda it: (prio.index(it["experiment"]) if it["experiment"] in prio else len(prio),
                                          it["identity"] not in ("base", "id01")))
    if quick:
        # shared, overloaded dev container: keep identities base/id01 and frontal conditions only
        items = [it for it in items if it["group"] == "dev_face" or (
            it["identity"] in ("base", "id01") and not str(it["condition"]).startswith(("selfie/", "yaw25/")))]
    todo = [(it, str(out)) for it in items if not (out / "results" / f"{it['item_id']}.json").exists()]
    print(f"{len(todo)} uncached", file=sys.stderr)
    if workers <= 1:
        for a in todo:
            print(*_run_one(a), file=sys.stderr)
    else:
        import multiprocessing as mp
        with mp.get_context("spawn").Pool(workers) as pool:
            for i, (iid, st) in enumerate(pool.imap_unordered(_run_one, todo)):
                print(f"[{i + 1}/{len(todo)}] {iid}: {st}", file=sys.stderr)


def load_results(out: Path) -> list[dict]:
    res = []
    for p in sorted((out / "results").glob("*.json")):
        try:
            r = json.loads(p.read_text())
        except Exception:  # noqa: BLE001
            continue
        if any(s.get("stage") in ("segment", "quality", "measure") and s.get("status") != "ok"
               for s in (r.get("diagnostics") or {}).get("stages", [])):
            continue          # upstream stage broken while another team was editing it -> rerun later
        res.append(r)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m aesthetica.recommend.audit")
    ap.add_argument("cmd", choices=["run", "report", "london", "london_report", "3dsk"])
    ap.add_argument("--out", default=None)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--quick", action="store_true", help="base/id01 identities and frontal conditions only")
    ap.add_argument("--md", default="research/reviews/recommendation_audit_v1.md")
    a = ap.parse_args(argv)
    out = Path(a.out) if a.out else repo_root() / DEFAULT_OUT
    if a.cmd == "run":
        run(out, a.workers, a.limit, a.quick)
    elif a.cmd == "london":
        run_london(out / "london", a.workers)
    elif a.cmd == "3dsk":
        run_london(out / "3dsk", a.workers, which="3dsk")
    elif a.cmd == "london_report":
        from ._audit_report import london_report
        london_report(out / "london", repo_root() / a.md)
    else:
        from ._audit_report import report
        report(out, repo_root() / a.md)


if __name__ == "__main__":
    main()
