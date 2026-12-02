"""Batch renderer for the synthetic ground-truth head (Team 16 validation harness).

Python API
----------
    from validation.harness.render import Renderer
    with Renderer() as r:
        side = r.render({"W": 960, "H": 1280, "f35": 26, "dist": 0.35, "yaw": 10}, "out/x.png")

CLI
---
    python -m validation.harness.render --views views.json --outdir validation/renders/test
    python -m validation.harness.render --view '{"f35":50,"dist":1.0}' --outdir /tmp/x --name test
    python -m validation.harness.render --selftest          # geometric verification (writes results/render_selftest.json)

View spec (all optional except as noted; Python snake_case)
-----------------------------------------------------------
W,H (px, default 960x1280)
f35 (35mm-equivalent focal, mm; via the 43.27 mm diagonal)  | fpx (focal in px)  | dolly
dolly: {"target_px": <px>, "ref_len_m": .., "ref_depth_m": ..}  -> fpx = target_px * (dist + ref_depth_m) / ref_len_m
       i.e. a length ref_len_m on a fronto-parallel plane ref_depth_m behind the frontal nose-tip plane is imaged
       at target_px pixels whatever the distance (defaults: outer-canthal distance & depth of the base GT, see
       DOLLY_DEFAULTS). Keeps face size constant while distance (perspective) varies.
dist (m): camera centre to the frontal nose-tip plane (camera-to-pivot = dist + 0.0945 m)
yaw, pitch, roll (deg): head rotation about the pivot (see geometry.py for sign conventions)
cam_yaw, cam_pitch, cam_roll (deg): camera orbit about the pivot / camera roll; tx, ty (m): camera shift in its
       own x/y axes (face off-centre, optical axis stays parallel)
identity: "base" or a deformed identity id (validation/out/identities/<id>.bin)
light: [x,y,z] world direction TO the key light, or {"az":deg,"el":deg} (az + = from image right, el + = above)
key_I, key_K (colour temperature, K), amb_I, amb_K, fill_I, fill_dir [x,y,z] or {"az","el"}, fill_K,
hemi_I, shadow (bool), shadow_radius (PCF penumbra, texels; 1 = hard)
bg: background, [r,g,b] 0..255 (default [154,154,154]) -- composited in Python from the RGBA render
exif_f35: optional value to *claim* in metadata (for crop / wrong-EXIF experiments); not used for rendering

Every render writes <name>.png (RGB), <name>_mask.png (head silhouette, alpha>0.5) and <name>.json (sidecar with
exact intrinsics, extrinsics, head transform, raw three.js matrices, relative pose and the view spec).
"""
from __future__ import annotations

import argparse
import copy
import functools
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

import cv2
import numpy as np

from .colour import kelvin_to_linear_srgb
from .geometry import (DIAG_35MM, VALIDATION_ROOT, HARNESS_DIR, ViewGeometry, relative_pose_deg, load_base_mesh,
                       load_identity_vertices)

NODE_PATH = os.environ.get("AESTHETICA_NODE_PATH", "/opt/node-tools/node_modules")
DRIVER = HARNESS_DIR / "web" / "render_driver.cjs"
DEFAULT_BG = [154, 154, 154]
SIDE_SCHEMA = "aesthetica.validation.render/1"

# Dolly-zoom reference (filled from the base-identity GT definition: outer canthi 33/263; see gt/README in harness)
DOLLY_DEFAULTS = {"ref_len_m": 0.0960, "ref_depth_m": 0.0335}
_dolly_file = HARNESS_DIR / "gt" / "dolly_reference.json"
if _dolly_file.exists():
    DOLLY_DEFAULTS.update(json.loads(_dolly_file.read_text()))


def _dir_from(spec, default):
    if spec is None:
        return list(default)
    if isinstance(spec, dict):
        az = np.radians(spec.get("az", 0.0)); el = np.radians(spec.get("el", 0.0))
        return [float(np.sin(az) * np.cos(el)), float(np.sin(el)), float(np.cos(az) * np.cos(el))]
    return [float(x) for x in spec]


def view_to_js(view: dict) -> dict:
    """Translate a Python view spec into render.html parameters (camelCase)."""
    v = dict(view)
    W = int(v.get("W", 960)); H = int(v.get("H", 1280))
    js = {"W": W, "H": H, "dist": float(v.get("dist", 1.0))}
    if "dolly" in v and v["dolly"]:
        d = {**DOLLY_DEFAULTS, **v["dolly"]}
        js["fpx"] = float(d["target_px"]) * (js["dist"] + float(d["ref_depth_m"])) / float(d["ref_len_m"])
    elif v.get("fpx") is not None:
        js["fpx"] = float(v["fpx"])
    else:
        js["fpx"] = float(v.get("f35", 50.0)) * np.hypot(W, H) / DIAG_35MM
    for k_py, k_js in (("yaw", "yaw"), ("pitch", "pitch"), ("roll", "roll"), ("cam_yaw", "camYaw"),
                       ("cam_pitch", "camPitch"), ("cam_roll", "camRoll"), ("tx", "tx"), ("ty", "ty")):
        js[k_js] = float(v.get(k_py, 0.0))
    js["identity"] = v.get("identity", "base") or "base"
    js["light"] = _dir_from(v.get("light"), [0.3, 0.5, 1.0])
    js["keyI"] = float(v.get("key_I", 2.0))
    js["ambI"] = float(v.get("amb_I", 0.6))
    js["fillI"] = float(v.get("fill_I", 0.0))
    js["hemiI"] = float(v.get("hemi_I", 0.0))
    js["fillLight"] = _dir_from(v.get("fill_dir"), [-0.6, 0.1, 1.0])
    for k_py, k_js in (("key_K", "keyColor"), ("amb_K", "ambColor"), ("fill_K", "fillColor"), ("hemi_K", "hemiSky")):
        if v.get(k_py):
            js[k_js] = kelvin_to_linear_srgb(float(v[k_py]))
    js["shadow"] = bool(v.get("shadow", True))
    js["shadowRadius"] = float(v.get("shadow_radius", 1.0))
    if v.get("near_far"):
        js["nearFar"] = [float(x) for x in v["near_far"]]
    return js


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


class Renderer:
    """One headless Chromium session; renders many views sequentially. Not thread-safe (use one per process)."""

    def __init__(self, timeout_s: float = 120.0, verbose: bool = False):
        self.timeout_s = timeout_s
        self.verbose = verbose
        self._httpd = None
        self._proc = None
        self._stderr = deque(maxlen=200)
        self._req = 0
        self.box = None

    # --- lifecycle
    def start(self):
        handler = functools.partial(_QuietHandler, directory=str(VALIDATION_ROOT))
        self._httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = self._httpd.server_address[1]
        threading.Thread(target=self._httpd.serve_forever, daemon=True).start()
        env = dict(os.environ, NODE_PATH=NODE_PATH)
        url = f"http://127.0.0.1:{port}/harness/web/render.html"
        self._proc = subprocess.Popen(["node", str(DRIVER), url], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True, bufsize=1, env=env)
        threading.Thread(target=self._drain_stderr, daemon=True).start()
        ready = self._read_response()
        if not ready.get("ok"):
            raise RuntimeError(f"renderer failed to start: {ready} {list(self._stderr)[-10:]}")
        self.box = ready.get("value")
        return self

    def _drain_stderr(self):
        for line in self._proc.stderr:
            self._stderr.append(line.rstrip())
            if self.verbose:
                print("[render]", line.rstrip(), file=sys.stderr)

    def _read_response(self):
        t0 = time.time()
        while True:
            line = self._proc.stdout.readline()
            if not line:
                raise RuntimeError("render driver exited: " + "\n".join(list(self._stderr)[-20:]))
            if line.startswith("@@"):
                return json.loads(line[2:])
            if time.time() - t0 > self.timeout_s:
                raise TimeoutError("render driver timeout")

    def _call(self, req: dict) -> dict:
        self._req += 1
        req["id"] = self._req
        self._proc.stdin.write(json.dumps(req) + "\n")
        self._proc.stdin.flush()
        resp = self._read_response()
        if not resp.get("ok"):
            raise RuntimeError(f"render error: {resp.get('error')} | {list(self._stderr)[-5:]}")
        return resp

    def close(self):
        if self._proc and self._proc.poll() is None:
            try:
                self._call({"cmd": "quit"})
            except Exception:
                pass
            try:
                self._proc.wait(timeout=10)
            except Exception:
                self._proc.kill()
        if self._httpd:
            self._httpd.shutdown()
        self._proc = None; self._httpd = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *a):
        self.close()

    # --- rendering
    def eval(self, expr: str):
        return self._call({"cmd": "eval", "expr": expr})["value"]

    def render(self, view: dict, out_png: str | Path, write_sidecar: bool = True, write_mask: bool = True,
               extra: dict | None = None) -> dict:
        out_png = Path(out_png)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        js = view_to_js(view)
        tmp = out_png.with_suffix(".rgba.png")
        t0 = time.time()
        resp = self._call({"cmd": "render", "view": js, "out": str(tmp)})
        dt = time.time() - t0
        rgba = cv2.imread(str(tmp), cv2.IMREAD_UNCHANGED)
        tmp.unlink(missing_ok=True)
        rgb, mask = composite(rgba, view.get("bg", DEFAULT_BG))
        cv2.imwrite(str(out_png), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_PNG_COMPRESSION, 3])
        if write_mask:
            cv2.imwrite(str(out_png.with_name(out_png.stem + "_mask.png")), mask, [cv2.IMWRITE_PNG_BILEVEL, 1])
        side = build_sidecar(view, js, resp["meta"], image=out_png.name, render_time_s=dt)
        if extra:
            side.update(extra)
        if write_sidecar:
            out_png.with_suffix(".json").write_text(json.dumps(side, indent=1))
        return side

    def position_pass(self, view: dict, pixels) -> tuple[np.ndarray, dict]:
        js = view_to_js(view)
        resp = self._call({"cmd": "position", "view": js, "pixels": [[int(c), int(r)] for c, r in pixels]})
        return np.asarray(resp["values"], float), resp["meta"]


def composite(rgba_bgra: np.ndarray, bg) -> tuple[np.ndarray, np.ndarray]:
    """Composite the un-premultiplied RGBA render (as read by cv2: BGRA) over a background. Returns RGB uint8, mask."""
    if rgba_bgra.shape[2] == 3:
        rgb = cv2.cvtColor(rgba_bgra, cv2.COLOR_BGR2RGB)
        return rgb, np.full(rgb.shape[:2], 255, np.uint8)
    fg = cv2.cvtColor(rgba_bgra[:, :, :3], cv2.COLOR_BGR2RGB).astype(np.float32)
    a = rgba_bgra[:, :, 3:4].astype(np.float32) / 255.0
    if isinstance(bg, np.ndarray):
        bgi = bg.astype(np.float32)
    else:
        bgi = np.empty_like(fg); bgi[:] = np.asarray(bg, np.float32)[None, None, :3]
    out = fg * a + bgi * (1 - a)
    mask = (rgba_bgra[:, :, 3] > 127).astype(np.uint8) * 255
    return np.clip(out + 0.5, 0, 255).astype(np.uint8), mask


_NOSE_TIP_IDX = None


def nose_tip_vertex() -> int:
    """Index of the base-mesh vertex with max z (frontal nose tip) among vertices near the midline."""
    global _NOSE_TIP_IDX
    if _NOSE_TIP_IDX is None:
        v, f, _ = load_base_mesh()
        cand = np.where(np.abs(v[:, 0]) < 0.3)[0]
        _NOSE_TIP_IDX = int(cand[np.argmax(v[cand, 2])])
    return _NOSE_TIP_IDX


def build_sidecar(view: dict, js: dict, meta: dict, image: str, render_time_s: float = None) -> dict:
    vg = ViewGeometry.from_meta(meta)
    K = vg.K
    W, H = vg.W, vg.H
    f35_eff = K[0, 0] * DIAG_35MM / np.hypot(W, H)
    pose = relative_pose_deg(vg)
    verts = load_identity_vertices(js.get("identity", "base"))
    nt_world = vg.mesh_to_world(verts[nose_tip_vertex()][None])[0]
    cc = vg.cam_center
    pivot_world = vg.M_pivot[:3, 3]
    side = {
        "schema": SIDE_SCHEMA,
        "image": image, "mask": Path(image).stem + "_mask.png",
        "W": W, "H": H,
        "view": copy.deepcopy(view), "js_params": js,
        "intrinsics": {"fx": K[0, 0], "fy": K[1, 1], "cx": K[0, 2], "cy": K[1, 2], "K": K.tolist(),
                        "f35_effective": f35_eff, "fov_y_deg": meta["fovY_deg"],
                        "pixel_convention": "corner: (0,0)=top-left corner of top-left pixel; pixel (c,r) centre at "
                                            "(c+0.5,r+0.5); subtract 0.5 from cx,cy for OpenCV centre convention",
                        "distortion": [0, 0, 0, 0, 0]},
        "extrinsics": {"R_world_to_cam": vg.R_cv.tolist(), "t_world_to_cam": vg.t_cv.tolist(),
                        "camera_center_world": cc.tolist(), "convention": "OpenCV camera (x right, y down, z forward); "
                        "world = three.js world in metres"},
        "head": {"M_mesh_to_world": vg.M_head.tolist(), "M_headframe_to_world": vg.M_pivot.tolist(),
                  "R_head_to_cam": vg.R_head_cam.tolist(),
                  "t_head_to_cam": (vg.R_cv @ pivot_world + vg.t_cv).tolist(),
                  "pose_rel_deg": {k: pose[k] for k in ("yaw", "pitch", "roll")},
                  "identity": meta.get("identity"), "model_unit_m": meta.get("S")},
        "distances": {"camera_to_nose_plane_m": js["dist"], "camera_to_pivot_m": float(np.linalg.norm(cc - pivot_world)),
                       "camera_to_nose_tip_m": float(np.linalg.norm(cc - nt_world)),
                       "nose_tip_depth_cv_m": float(vg.world_to_cam(nt_world[None])[0, 2])},
        "three": {k: meta[k] for k in ("projectionMatrix", "matrixWorldInverse", "headMatrixWorld", "pivotMatrixWorld",
                                         "cameraMatrixWorld", "near", "far", "threeRevision")},
        "lighting": {"key_dir_world": meta.get("keyLightWorldDir"), "key_I": js["keyI"], "amb_I": js["ambI"],
                      "key_K": view.get("key_K"), "amb_K": view.get("amb_K"), "fill_I": js["fillI"],
                      "shadow": js["shadow"], "shadow_radius": js["shadowRadius"]},
        "exif_f35_claimed": view.get("exif_f35", None),
        "render_time_s": render_time_s,
    }
    return side


# ------------------------------------------------------------------------------------------------ selftest

def selftest(outdir: Path, n_vertices: int = 400, seed: int = 0) -> dict:
    """Geometric verification of the exported matrices against the actual rasterised image.

    (1) Position pass: for random visible vertices, project with the exported matrices, read the rendered
        surface position at that pixel (float render target, pixel-centre sampling) and re-project it; the
        2D distance between the vertex projection and the re-projected rendered surface point must be < 1 px
        (it is bounded by half a pixel diagonal + rasterisation precision).
    (2) Nose tip: projected nose-tip vertex vs the rendered surface at that pixel (3D distance, mm).
    (3) Silhouette: rasterise the mesh in Python with the exported matrices and compare with the WebGL alpha
        mask (IoU, mean |boundary offset| in px).
    (4) K/R/t pinhole projection == raw three.js matrix projection.
    """
    from .geometry import load_base_mesh, vertex_normals
    rng = np.random.default_rng(seed)
    outdir.mkdir(parents=True, exist_ok=True)
    v, f, _ = load_base_mesh()
    views = [
        {"name": "frontal_50mm_1m", "W": 960, "H": 1280, "f35": 50, "dist": 1.0},
        {"name": "selfie_26mm_035m", "W": 960, "H": 1280, "f35": 26, "dist": 0.35, "pitch": -8, "tx": 0.02, "ty": -0.03},
        {"name": "yaw35_pitch10_roll8", "W": 800, "H": 1000, "f35": 35, "dist": 0.6, "yaw": 35, "pitch": 10, "roll": 8},
        {"name": "orbit_cam", "W": 720, "H": 960, "f35": 70, "dist": 1.2, "cam_yaw": -20, "cam_pitch": 12, "cam_roll": 5, "yaw": 5},
        {"name": "ortho_like", "W": 1024, "H": 1024, "dolly": {"target_px": 380}, "dist": 50.0},
    ]
    report = {"views": []}
    with Renderer() as r:
        report["three_box"] = r.box
        cs = r.eval("window.vertexChecksum()")
        report["vertex_checksum_js"] = cs
        report["vertex_checksum_py"] = {"n": int(len(v)), "sum": float(v.astype(np.float32).astype(np.float64).sum())}
        for view in views:
            name = view.pop("name")
            side = r.render(view, outdir / f"{name}.png")
            vg = ViewGeometry.from_meta(side)
            vw = vg.mesh_to_world(v)
            uv, depth = vg.project_world(vw)
            uvK, _ = vg.project_world_K(vw)
            kdiff = float(np.abs(uv - uvK).max())
            # visible vertices: facing camera & inside image; check occlusion via position pass itself
            vn = vertex_normals(v, f)
            nw = vn @ vg.M_head[:3, :3].T
            nw /= np.linalg.norm(nw, axis=1, keepdims=True)
            facing = -np.einsum("ij,ij->i", nw, (vw - vg.cam_center) / np.linalg.norm(vw - vg.cam_center, axis=1, keepdims=True))
            inside = (uv[:, 0] > 2) & (uv[:, 0] < vg.W - 2) & (uv[:, 1] > 2) & (uv[:, 1] < vg.H - 2)
            cand = np.where(inside & (facing > 0.3))[0]
            sel = rng.choice(cand, size=min(n_vertices, len(cand)), replace=False)
            nt = nose_tip_vertex()
            sel = np.r_[nt, sel]
            pix = np.floor(uv[sel]).astype(int)
            vals, _ = r.position_pass(view, pix)
            hit = vals[:, 3] > 0.5
            p_r = vals[:, :3]
            uv_r, _ = vg.project_world(vg.mesh_to_world(p_r))
            d2 = np.linalg.norm(uv_r - uv[sel], axis=1)
            d3_mm = np.linalg.norm(vg.mesh_to_world(p_r) - vw[sel], axis=1) * 1000
            # "same surface" = rendered point within 3 px footprint in 3D of the vertex (else occluded by other part)
            px_mm = depth[sel] / vg.K[0, 0] * 1000
            same = hit & (d3_mm < 3 * px_mm + 0.5)
            # sharp test: the surface point rendered at pixel centre (c+0.5,r+0.5) must re-project onto that centre
            ctr_err = np.linalg.norm(uv_r - (pix + 0.5), axis=1)
            # silhouette
            mask = cv2.imread(str(outdir / f"{name}_mask.png"), cv2.IMREAD_GRAYSCALE) > 127
            ss = 4
            canvas = np.zeros((vg.H * ss, vg.W * ss), np.uint8)
            # corner convention -> cv2 integer-centre convention on the supersampled grid, 4 fractional bits
            tri = np.round((uv[f] * ss - 0.5) * 16).astype(np.int32)
            front = depth[f].min(1) > 0
            for t in tri[front]:      # fillPoly on a list uses even-odd filling -> draw triangles one by one
                cv2.fillConvexPoly(canvas, t, 255, lineType=cv2.LINE_8, shift=4)
            py_mask = cv2.resize(canvas, (vg.W, vg.H), interpolation=cv2.INTER_AREA) > 127
            inter = (mask & py_mask).sum(); union = (mask | py_mask).sum()
            # boundary offset: distance transform of each boundary to the other
            def boundary(m):
                return m ^ cv2.erode(m.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
            bm, bp = boundary(mask), boundary(py_mask)
            dt_p = cv2.distanceTransform((~bp).astype(np.uint8), cv2.DIST_L2, 5)
            bnd = float(dt_p[bm].mean())
            rec = {"name": name, "view": view, "pose_rel": side["head"]["pose_rel_deg"],
                   "f35_effective": side["intrinsics"]["f35_effective"],
                   "K_vs_three_max_px": kdiff,
                   "n_checked": int(len(sel)), "n_same_surface": int(same.sum()),
                   "reproj_px_median": float(np.median(d2[same])), "reproj_px_p95": float(np.percentile(d2[same], 95)),
                   "reproj_px_max": float(d2[same].max()),
                   "pixel_centre_reproj_px_median": float(np.median(ctr_err[hit])),
                   "pixel_centre_reproj_px_max": float(ctr_err[hit].max()),
                   "nose_tip": {"uv": uv[nt].tolist(), "rendered_point_dist_mm": float(d3_mm[0]),
                                "reproj_px": float(d2[0]), "px_footprint_mm": float(px_mm[0])},
                   "silhouette_iou": float(inter / union), "silhouette_boundary_mean_px": bnd,
                   "pass": bool(np.percentile(d2[same], 99) < 1.0 and kdiff < 1e-6 and d2[0] < 1.0
                                and float(ctr_err[hit].max()) < 0.05)}
            report["views"].append(rec)
            print(json.dumps({k: rec[k] for k in ("name", "n_same_surface", "reproj_px_median", "reproj_px_max",
                                                  "pixel_centre_reproj_px_max",
                                                  "silhouette_iou", "silhouette_boundary_mean_px", "pass")}))
    report["all_pass"] = all(x["pass"] for x in report["views"])
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--views", help="JSON file: list of view specs, each with a 'name'")
    ap.add_argument("--view", help="single view spec as JSON string")
    ap.add_argument("--name", default="view")
    ap.add_argument("--outdir", default=str(VALIDATION_ROOT / "renders" / "adhoc"))
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args(argv)
    outdir = Path(a.outdir)
    if a.selftest:
        rep = selftest(VALIDATION_ROOT / "renders" / "selftest")
        (VALIDATION_ROOT / "results").mkdir(exist_ok=True)
        (VALIDATION_ROOT / "results" / "render_selftest.json").write_text(json.dumps(rep, indent=1))
        print("ALL PASS" if rep["all_pass"] else "SELFTEST FAILED")
        return 0 if rep["all_pass"] else 1
    views = []
    if a.views:
        views = json.loads(Path(a.views).read_text())
    if a.view:
        views.append({"name": a.name, **json.loads(a.view)})
    with Renderer(verbose=a.verbose) as r:
        for v in views:
            v = dict(v); name = v.pop("name")
            side = r.render(v, outdir / f"{name}.png")
            print(name, f"{side['render_time_s']:.2f}s", side["head"]["pose_rel_deg"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
