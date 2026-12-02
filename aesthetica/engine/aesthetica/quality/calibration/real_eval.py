"""Run segment + assess over the documented real-face sets (London Face Research Lab set, 3DSK; CC BY 4.0) and
store per-image results (issues + metric values only - NO images or landmarks) as JSONL in a git-ignored folder.

python -m aesthetica.quality.calibration.real_eval run [--limit N] [--out NAME]
python -m aesthetica.quality.calibration.real_eval summarize [--out NAME]

These are well-lit, unfiltered studio photos, so most issue types should essentially never fire; pose/expression
issues are expected on London's 3/4, profile and smiling variants.
"""
from __future__ import annotations
import argparse
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from aesthetica.paths import repo_root
from .sources import OUT

DATA = repo_root() / "data"
EVAL = OUT / "real_eval"


# Evaluation subset (CPU budget in the shared container): all front views (neutral + smiling) and all 3DSK images,
# every 3rd identity of the 3/4 views and every 6th identity of the profile views.
STRIDE = {"front": 1, "3quarter": 3, "profile": 6}


def image_list(full: bool = False) -> list[tuple[str, str, Path]]:
    items = []
    for d in sorted((DATA / "face_research_lab_london" / "images").glob("*")):
        if d.is_dir():
            kind = "front" if d.name.endswith("front") else ("3quarter" if "3quarter" in d.name else "profile")
            for k, p in enumerate(sorted(d.glob("*.jpg"))):
                if full or k % STRIDE[kind] == 0:
                    items.append(("london", d.name, p))
    for p in sorted((DATA / "3dsk_face_set" / "images").glob("*/*.jpg")):
        items.append(("3dsk", "neutral_front", p))
    return items


def _compact(m):
    if isinstance(m, dict):
        return {k: _compact(v) for k, v in m.items() if k not in ("trace", "light_dir_head_note", "frame")}
    if isinstance(m, list) and len(m) > 20:
        return None
    return m


def run(limit: int | None, name: str, start: int = 0, views: str | None = None):
    from aesthetica.io import load_image
    from aesthetica.detect import detect_faces
    from aesthetica.segment import segment
    from aesthetica.quality import assess
    EVAL.mkdir(parents=True, exist_ok=True)
    out = EVAL / f"{name}.jsonl"
    done = set()
    if out.exists():
        for line in out.read_text().splitlines():
            try:
                done.add(json.loads(line)["file"])
            except Exception:
                pass
    items = image_list()[start:limit]
    if views:
        keys = views.split(",")
        items = [it for it in items if any(k in it[1] for k in keys)]
    t0 = time.time()
    with open(out, "a") as fh:
        for k, (dset, view, p) in enumerate(items):
            rel = str(p.relative_to(DATA))
            if rel in done:
                continue
            rec = {"set": dset, "view": view, "file": rel}
            try:
                img = load_image(str(p))
                faces = detect_faces(img, tta=0)
                face = faces[0] if faces else None
                masks = segment(img, face)
                rep = assess(img, face, None, masks)
                rec.update({"face_detected": face is not None, "n_faces": len(faces), "overall_label": rep.overall_label,
                            "issues": [{"id": i.id, "type": i.type, "severity": i.severity, "detection": i.detection}
                                       for i in rep.issues],
                            "regions": {r: v["label"] for r, v in rep.region_reliability.items()},
                            "expression": rep.expression, "metrics": _compact(rep.to_dict()["metrics"])})
            except Exception as e:  # keep going
                rec["error"] = f"{type(e).__name__}: {e}"
            fh.write(json.dumps(rec, default=lambda o: None) + "\n")
            fh.flush()
            if k % 25 == 0:
                print(f"{k}/{len(items)} {time.time() - t0:.0f}s", flush=True)


def load(name: str) -> list[dict]:
    return [json.loads(l) for l in (EVAL / f"{name}.jsonl").read_text().splitlines() if l.strip()]


def summarize(name: str) -> dict:
    recs = load(name)
    groups = defaultdict(list)
    for r in recs:
        groups[(r["set"], r["view"])].append(r)
    out = {}
    for g, rs in sorted(groups.items()):
        n = len(rs)
        det = [r for r in rs if r.get("face_detected")]
        c = Counter()
        cs = Counter()
        for r in det:
            seen = set()
            for i in r.get("issues", []):
                key = i["type"] if not i["id"].startswith(("occlusion.hair.", "occlusion.object.", "occlusion.self.",
                                                          "occlusion.cropped.")) else i["id"]
                if key not in seen:
                    c[key] += 1
                    seen.add(key)
                    if i["severity"] not in ("info", "minor"):
                        cs[key] += 1
        eyes = Counter()
        for r in det:
            es = (r.get("expression") or {}).get("eye_state") or {}
            for side in ("r", "l"):
                if side in es:
                    eyes[es[side]["state"]] += 1
        out[f"{g[0]}/{g[1]}"] = {"n": n, "n_face": len(det), "errors": sum("error" in r for r in rs),
                                 "eye_state_per_eye": dict(eyes),
                                 "labels": dict(Counter(r.get("overall_label") for r in det)),
                                 "issue_rate": {k: round(v / max(len(det), 1), 3) for k, v in c.most_common()},
                                 "issue_rate_moderate_plus": {k: round(v / max(len(det), 1), 3) for k, v in cs.most_common()}}
    (EVAL / f"{name}_summary.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "summarize"])
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default="v1")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--views", default=None, help="comma-separated substrings of view names, e.g. 3quarter,profile")
    a = ap.parse_args()
    if a.cmd == "run":
        run(a.limit, a.out, a.start, a.views)
    else:
        print(json.dumps(summarize(a.out), indent=1))
