"""Same-subject check (fusion.identity) FAR/FRR on pairs NOT used in the fusion team's calibration.

The calibration (engine/aesthetica/fusion/_dev_identity_calib.py) used all 102 London people with views nf, sf, nl3,
nr3. Here: (a) London pairs involving the smiling 3/4 views (sl3, sr3), which were not used (same people, novel
views); (b) 3DSK neutral fronts (100 people never used by the identity calibration) for false accepts between new
identities, and London-vs-3DSK cross pairs. Embeddings are computed in memory with the engine's own
`fusion.identity.embed_input`; only similarities are stored (validation/out/v3/same_subject_pairs.jsonl).
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path

import numpy as np

from validation.harness.geometry import OUT_DIR, VALIDATION_ROOT
from aesthetica.io import load_image
from aesthetica.detect import detect_faces
from aesthetica.geometry import estimate_camera_pose
from aesthetica.fusion import identity as I

ROOT = VALIDATION_ROOT.parent
LON = ROOT / "data" / "face_research_lab_london" / "images"
TDSK = ROOT / "data" / "3dsk_face_set" / "images"
VIEWS = {"nf": "neutral_front", "nl3": "neutral_left_3quarter", "sl3": "smiling_left_3quarter", "sr3": "smiling_right_3quarter"}


def embed(path):
    img = load_image(str(path))
    f = detect_faces(img, tta=1)
    if not f:
        return None, None
    try:
        yaw = float(estimate_camera_pose(img, f[0]).yaw)
    except Exception:
        yaw = None
    e = I.embed_input(img, f[0])
    return (None if e is None else np.asarray(e, float)), yaw


def main():
    E = {}
    for v, fd in VIEWS.items():
        for p in sorted((LON / fd).glob("*.jpg")):
            E[("london", p.stem.split("_")[0], v)] = embed(p)
        print(v, "done", flush=True)
    for sex in ("female", "male"):
        for p in sorted((TDSK / sex).glob("*.jpg")):
            E[("3dsk", f"{sex}/{p.stem}", "nf")] = embed(p)
    print("3dsk done", flush=True)
    out = open(OUT_DIR / "v3" / "same_subject_pairs.jsonl", "w")

    def rec(a, b, same, kind):
        ea, ya = E[a]; eb, yb = E[b]
        if ea is None or eb is None:
            return
        cls = I.pair_class(ya, yb)
        s = I.centred_cos(ea, eb)
        out.write(json.dumps({"a": list(a), "b": list(b), "same_person": same, "kind": kind, "class": cls,
                              "yaw_a": ya, "yaw_b": yb, "sim": s, "decision": I.judge(s, cls, None)}) + "\n")
    lon_ids = sorted({k[1] for k in E if k[0] == "london"})
    novel = [("nf", "sl3"), ("nf", "sr3"), ("sl3", "sr3"), ("nl3", "sl3")]
    for va, vb in novel:
        for sid in lon_ids:
            if ("london", sid, va) in E and ("london", sid, vb) in E:
                rec(("london", sid, va), ("london", sid, vb), True, f"london_same_{va}_{vb}")
        rng = np.random.default_rng(5)
        for sid in lon_ids:                     # 3 random different-person partners per subject
            for other in rng.choice([x for x in lon_ids if x != sid], 3, replace=False):
                if ("london", sid, va) in E and ("london", other, vb) in E:
                    rec(("london", sid, va), ("london", other, vb), False, f"london_diff_{va}_{vb}")
    tk = sorted(k for k in E if k[0] == "3dsk")
    for a, b in itertools.combinations(tk, 2):
        if a[1].split("/")[0] == b[1].split("/")[0]:        # same sex (harder)
            rec(a, b, False, "3dsk_diff_same_sex")
    rng = np.random.default_rng(9)
    for a in tk:
        for sid in rng.choice(lon_ids, 3, replace=False):
            rec(a, ("london", sid, "nf"), False, "3dsk_vs_london_diff")
    out.close()
    print("done")


if __name__ == "__main__":
    main()
