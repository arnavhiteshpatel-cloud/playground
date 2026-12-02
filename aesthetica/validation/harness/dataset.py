"""Dataset generation (experiment suites -> renders + degraded images + GT + manifest) and read API.

Generate (validation team):
    python -m validation.harness.dataset generate --split dev [--experiments yaw_sweep,blur] [--identities base]
    python -m validation.harness.dataset generate --split heldout          # validation team only
    python -m validation.harness.dataset stats --split dev

Layout (all git-ignored):
    validation/renders/<split>/<identity>/<viewhash>.png|_mask.png|.json|.gt.npz   clean renders (shared cache)
    validation/out/datasets/<split>/<experiment>/<item_id>.(png|jpg|webp) + .gt.npz degraded items
    validation/out/datasets/<split>/manifest.jsonl                                  one record per item

Read API (engine teams: DEVELOPMENT split only):
    from validation.harness.dataset import Dataset
    ds = Dataset("dev")
    for rec in ds.records(experiment="yaw_sweep"):
        rgb = rec.image()            # HxWx3 uint8
        gt = rec.gt()                # dict: uv (478,2) px, visible, vis_class, in_frame, occluded_2d, scale_px, ...
        K = rec.K                    # effective intrinsics of THIS image (after resize/crop), corner pixel convention
        rec.params                   # condition parameters (e.g. {"yaw": 30})
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import yaml

from .geometry import VALIDATION_ROOT, OUT_DIR, ViewGeometry
from .landmark_sets import NAMED

EXP_DIR = VALIDATION_ROOT / "experiments"
RENDER_ROOT = VALIDATION_ROOT / "renders"
DATA_ROOT = OUT_DIR / "datasets"
SPLITS = ("dev", "heldout", "heldout_v2", "heldout_v3")


# ------------------------------------------------------------------------------------------------ suite expansion

def load_suite():
    common = yaml.safe_load((EXP_DIR / "common.yaml").read_text())
    exps = []
    for f in ("pose.yaml", "distance_focal.yaml", "lighting.yaml", "degradations.yaml", "scenarios.yaml", "fresh_v2.yaml", "fresh_v3.yaml"):
        d = yaml.safe_load((EXP_DIR / f).read_text())
        for e in d["experiments"]:
            e["_file"] = f
            exps.append(e)
    return common, exps


def view_hash(view: dict) -> str:
    return hashlib.sha1(json.dumps(view, sort_keys=True).encode()).hexdigest()[:16]


def _set_param(view, param, value, exp):
    if param == "preset":
        view.update(copy.deepcopy(exp["presets"][value]))
    else:
        view[param] = copy.deepcopy(value)


def build_items(split: str, common=None, exps=None, only_exps=None, only_ids=None) -> list[dict]:
    if common is None:
        common, exps = load_suite()
    ids = common["identities"][split]
    if only_ids:
        ids = [i for i in ids if i in only_ids]
    seed0 = common["seeds"][split]
    items = []
    for ei, e in enumerate(exps):
        if only_exps and e["name"] not in only_exps:
            continue
        if split not in (e.get("values") or e.get("conditions") or e.get("n") or {split: 1}) and e["kind"] != "render_degrade":
            continue
        if e["kind"] == "render_degrade" and split not in e.get("splits", ("dev", "heldout")):
            continue
        for ident in ids:
            if e["kind"] == "render":
                for v in e["values"][split]:
                    view = copy.deepcopy(common["base_view"]); view.update(copy.deepcopy(e.get("view", {})))
                    _set_param(view, e["param"], v, e)
                    view["identity"] = ident
                    cond = v if not isinstance(v, dict) else "_".join(f"{k}{v[k]}" for k in v)
                    items.append({"experiment": e["name"], "condition": f"{e['param']}={cond}", "identity": ident,
                                  "params": {e["param"]: v}, "view": view, "ops": [], "seed": 0})
            elif e["kind"] == "degrade":
                for src in e["sources"]:
                    for ci, c in enumerate(e["conditions"][split]):
                        view = copy.deepcopy(common["sources"][src]); view["identity"] = ident
                        items.append({"experiment": e["name"], "condition": f"{src}/{c['name']}", "identity": ident,
                                      "params": {"source": src, "condition": c["name"]}, "view": view,
                                      "ops": c["ops"], "seed": seed0 + 97 * ei + 13 * ci + hash_int(ident)})
            elif e["kind"] == "render_degrade":
                for r in e["renders"]:
                    view = copy.deepcopy(r["view"]); view["identity"] = ident
                    items.append({"experiment": e["name"], "condition": r["name"], "identity": ident,
                                  "params": {k: r[k] for k in r if k not in ("view", "ops", "name")},
                                  "view": view, "ops": r["ops"], "seed": 0})
            elif e["kind"] == "scenario":
                rng = np.random.default_rng(seed0 + 1000 * ei + hash_int(ident))
                for k in range(e["n"][split]):
                    view = copy.deepcopy(e["view"]); view["identity"] = ident
                    jit = {}
                    for key, (lo, hi) in e["jitter"].items():
                        jit[key] = float(np.round(rng.uniform(lo, hi), 4))
                    la, le = jit.pop("light_az", None), jit.pop("light_el", None)
                    view.update(jit)
                    if la is not None:
                        view["light"] = {"az": la, "el": le}
                    items.append({"experiment": e["name"], "condition": f"sample{k:02d}", "identity": ident,
                                  "params": {**jit, **({"light_az": la, "light_el": le} if la is not None else {})},
                                  "view": view, "ops": e.get("ops", []), "seed": seed0 + 31 * k + hash_int(ident)})
            else:
                raise ValueError(e["kind"])
    for it in items:
        it["split"] = split
        it["item_id"] = f"{it['experiment']}__{it['identity']}__{it['condition']}".replace("/", "-").replace("=", "")
    return items


def hash_int(s: str) -> int:
    return int(hashlib.md5(s.encode()).hexdigest()[:6], 16) % 10007


# ------------------------------------------------------------------------------------------------ generation

def _frontal_scale_px(side: dict, gtd: dict) -> float:
    """Pose-independent scale: frontal-equivalent outer-canthal distance in px = f * |P33-P263| / Z(midpoint)."""
    vg = ViewGeometry.from_meta(side)
    p = gtd["p_mesh"]
    a, b = vg.mesh_to_world(p[[NAMED["exocanthion_r"], NAMED["exocanthion_l"]]])
    z = vg.world_to_cam(((a + b) / 2)[None])[0, 2]
    return float(vg.K[0, 0] * np.linalg.norm(a - b) / z)


def render_and_gt(renderer, view: dict, split: str, gt_cache: dict) -> tuple[Path, dict]:
    from .gt_landmarks import gt_for_view, load_definition
    ident = view.get("identity", "base")
    h = view_hash(view)
    png = RENDER_ROOT / split / ident / f"{h}.png"
    gtp = png.with_suffix(".gt.npz")
    if png.exists() and gtp.exists() and png.with_suffix(".json").exists():
        return png, json.loads(png.with_suffix(".json").read_text())
    side = renderer.render(view, png)
    if ident not in gt_cache:
        gt_cache[ident] = (load_definition(ident, "mp"), load_definition(ident, "transported") if ident != "base" else None)
    gtd, gtt = gt_cache[ident]
    g = gt_for_view(side, gtd, ident)
    extra = {}
    if gtt is not None:
        vg = ViewGeometry.from_meta(side)
        extra["uv_transported"] = vg.project_mesh(gtt["p_mesh"])[0].astype(np.float32)
    np.savez_compressed(gtp, uv=g["uv"].astype(np.float64), depth_m=g["depth_m"].astype(np.float32),
                        visible=g["visible"], vis_class=g["vis_class"], in_frame=g["in_frame"],
                        facing_cos=g["facing_cos"].astype(np.float32), occluder_gap_m=g["occluder_gap_m"].astype(np.float32),
                        p_cam_m=g["p_cam_m"].astype(np.float32), p_head_m=gtd["p_head_m"].astype(np.float32),
                        stable_core=gtd["stable_core"], scale_px=np.float64(_frontal_scale_px(side, gtd)),
                        occluded_2d=np.zeros(len(g["uv"]), bool), **extra)
    return png, side


def generate(split: str, only_exps=None, only_ids=None, verbose=True):
    from .render import Renderer
    from .degrade import make_ctx, apply_chain, finalize_gt, save_image
    items = build_items(split, only_exps=only_exps, only_ids=only_ids)
    out_root = DATA_ROOT / split
    out_root.mkdir(parents=True, exist_ok=True)
    man_path = out_root / "manifest.jsonl"
    existing = {}
    if man_path.exists():
        for line in man_path.read_text().splitlines():
            r = json.loads(line); existing[r["item_id"]] = r
    gt_cache = {}
    t0 = time.time()
    n_new = 0
    with Renderer() as r:
        for k, it in enumerate(items):
            if it["item_id"] in existing and (VALIDATION_ROOT / existing[it["item_id"]]["image"]).exists():
                continue
            png, side = render_and_gt(r, it["view"], split, gt_cache)
            gt_clean = dict(np.load(png.with_suffix(".gt.npz")))
            rec = {k2: it[k2] for k2 in ("item_id", "split", "experiment", "condition", "identity", "params", "view",
                                         "ops", "seed")}
            rec["render"] = str(png.relative_to(VALIDATION_ROOT))
            rec["sidecar"] = str(png.with_suffix(".json").relative_to(VALIDATION_ROOT))
            rec["pose_rel_deg"] = side["head"]["pose_rel_deg"]
            rec["distances"] = side["distances"]
            rec["f35_effective_render"] = side["intrinsics"]["f35_effective"]
            rec["exif_f35_claimed"] = it["view"].get("exif_f35")
            K = np.array(side["intrinsics"]["K"])
            if it["ops"]:
                img = cv2.cvtColor(cv2.imread(str(png)), cv2.COLOR_BGR2RGB)
                mask = cv2.imread(str(png.with_name(png.stem + "_mask.png")), cv2.IMREAD_GRAYSCALE)
                ctx = make_ctx(img, gt_clean["uv"], mask, scale_px=float(gt_clean["scale_px"]))
                img2, ctx = apply_chain(img, it["ops"], ctx, seed=it["seed"])
                fin = finalize_gt(ctx, img2.shape)
                dst = out_root / it["experiment"] / it["item_id"]
                dst.parent.mkdir(parents=True, exist_ok=True)
                path = save_image(dst, img2, ctx)
                perm = fin["index_perm"] if fin["index_perm"] is not None else np.arange(len(fin["uv"]))
                g = {kk: (vv[perm] if isinstance(vv, np.ndarray) and vv.ndim >= 1 and len(vv) == len(perm) else vv)
                     for kk, vv in gt_clean.items() if kk != "p_head_m"}
                g["p_head_m"] = gt_clean["p_head_m"]   # un-mirrored identity frame, original indexing (see index_perm)
                if "uv_transported" in g:
                    ut = g["uv_transported"].astype(np.float64)
                    A = np.array(fin["A_orig_to_img"])
                    g["uv_transported"] = (ut @ A[:, :2].T + A[:, 2]).astype(np.float32)
                g["uv"] = fin["uv"]; g["in_frame"] = fin["in_frame"]; g["occluded_2d"] = fin["occluded_2d"]
                g["visible"] = g["visible"] & fin["in_frame"] & ~fin["occluded_2d"]
                vc = g["vis_class"].copy(); vc[~fin["in_frame"] | fin["occluded_2d"]] = 0; g["vis_class"] = vc
                g["scale_px"] = np.float64(fin["scale_px"])
                g["index_perm"] = perm
                gt_path = path.with_name(path.name.rsplit(".", 1)[0] + ".gt.npz")
                np.savez_compressed(gt_path, **g)
                A = np.array(fin["A_orig_to_img"])
                rec["image"] = str(path.relative_to(VALIDATION_ROOT))
                rec["gt"] = str(gt_path.relative_to(VALIDATION_ROOT))
                rec["mirrored"] = bool(fin["mirrored"])
                if not fin["mirrored"]:
                    K2 = np.array([[A[0, 0] * K[0, 0], 0, A[0, 0] * K[0, 2] + A[0, 2]],
                                   [0, A[1, 1] * K[1, 1], A[1, 1] * K[1, 2] + A[1, 2]], [0, 0, 1]])
                else:
                    K2 = None
                rec["image_size"] = [int(img2.shape[1]), int(img2.shape[0])]
                rec["degrade_log"] = ctx.get("log", [])
            else:
                rec["image"] = rec["render"]
                rec["gt"] = str(png.with_suffix(".gt.npz").relative_to(VALIDATION_ROOT))
                rec["mirrored"] = False
                K2 = K
                rec["image_size"] = [side["W"], side["H"]]
            rec["K_effective"] = K2.tolist() if K2 is not None else None
            if K2 is not None:
                rec["f35_effective_image"] = float(K2[0, 0] * 43.2666 / np.hypot(*rec["image_size"]))
            existing[it["item_id"]] = rec
            n_new += 1
            if n_new % 25 == 0:
                _write_manifest(man_path, existing)
                if verbose:
                    print(f"[{split}] {k+1}/{len(items)} items, {time.time()-t0:.0f}s", flush=True)
    _write_manifest(man_path, existing)
    if verbose:
        print(f"[{split}] done: {n_new} new items, {len(existing)} total, {time.time()-t0:.0f}s")


def _write_manifest(path: Path, recs: dict):
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w") as f:
        for k in sorted(recs):
            f.write(json.dumps(recs[k]) + "\n")
    os.replace(tmp, path)


# ------------------------------------------------------------------------------------------------ read API

class Record:
    def __init__(self, d: dict):
        self.d = d

    def __getattr__(self, k):
        try:
            return self.d[k]
        except KeyError:
            raise AttributeError(k)

    @property
    def image_path(self) -> Path:
        return VALIDATION_ROOT / self.d["image"]

    def image(self) -> np.ndarray:
        bgr = cv2.imread(str(self.image_path), cv2.IMREAD_COLOR)
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

    def gt(self) -> dict:
        return dict(np.load(VALIDATION_ROOT / self.d["gt"]))

    def sidecar(self) -> dict:
        return json.loads((VALIDATION_ROOT / self.d["sidecar"]).read_text())

    @property
    def K(self):
        return None if self.d.get("K_effective") is None else np.array(self.d["K_effective"])


class Dataset:
    def __init__(self, split: str = "dev"):
        if split not in SPLITS:
            raise ValueError(split)
        if split.startswith("heldout") and os.environ.get("AESTHETICA_VALIDATION_TEAM") != "1":
            raise PermissionError("The held-out split is reserved for the independent validation team "
                                  "(set AESTHETICA_VALIDATION_TEAM=1 only if you are Team 16).")
        self.split = split
        self.path = DATA_ROOT / split / "manifest.jsonl"
        self._recs = [json.loads(l) for l in self.path.read_text().splitlines()] if self.path.exists() else []

    def __len__(self):
        return len(self._recs)

    def records(self, experiment=None, identity=None):
        for r in self._recs:
            if experiment and r["experiment"] != experiment:
                continue
            if identity and r["identity"] != identity:
                continue
            yield Record(r)

    def experiments(self):
        return sorted({r["experiment"] for r in self._recs})


def stats(split):
    ds = Dataset(split) if split == "dev" else (os.environ.__setitem__("AESTHETICA_VALIDATION_TEAM", "1") or Dataset(split))
    from collections import Counter
    c = Counter(r["experiment"] for r in ds._recs)
    files = set()
    for r in ds._recs:
        files.add(VALIDATION_ROOT / r["image"]); files.add(VALIDATION_ROOT / r["gt"])
        files.add(VALIDATION_ROOT / r["render"]); files.add(VALIDATION_ROOT / r["sidecar"])
        files.add((VALIDATION_ROOT / r["render"]).with_name(Path(r["render"]).stem + "_mask.png"))
        files.add((VALIDATION_ROOT / r["render"]).with_suffix(".gt.npz"))
    size = sum(f.stat().st_size for f in files if f.exists())
    renders = {r["render"] for r in ds._recs}
    return {"split": split, "n_items": len(ds), "n_unique_renders": len(renders), "bytes": size,
            "per_experiment": dict(sorted(c.items())), "identities": sorted({r["identity"] for r in ds._recs})}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["generate", "stats", "list"])
    ap.add_argument("--split", default="dev", choices=SPLITS)
    ap.add_argument("--experiments")
    ap.add_argument("--identities")
    a = ap.parse_args(argv)
    ex = a.experiments.split(",") if a.experiments else None
    ids = a.identities.split(",") if a.identities else None
    if a.cmd == "generate":
        generate(a.split, ex, ids)
    elif a.cmd == "list":
        items = build_items(a.split, only_exps=ex, only_ids=ids)
        print(len(items), "items;", len({view_hash(i["view"]) for i in items}), "unique renders")
    else:
        print(json.dumps(stats(a.split), indent=1))


if __name__ == "__main__":
    main()
