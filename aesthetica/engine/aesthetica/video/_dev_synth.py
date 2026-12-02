"""DEVELOPMENT-ONLY: synthetic videos for benchmarking the video / fusion / reconstruction modules.

Never imported by the engine at runtime. Requires the validation harness (headless Chromium renderer) and is only
allowed to use DEVELOPMENT identities (base, id01, id02, id03). Outputs go to the git-ignored folder
``validation/out/multiview_dev/`` (renders of a CC-BY head scan; never copy them into tracked folders).

Two kinds of synthetic video:

1. ``render_head_turn``: a *rendered* head-turn sequence of the harness head scan (exact cameras, exact 3D
   ground truth). Trajectory (12 s @ 30 fps = 360 frames): 1.5 s near-frontal hold (small sway), then a smooth
   yaw sweep 0 -> +60 -> 0 -> -60 -> 0 deg over 10 s (peak 38 deg/s) with a +-4 deg nod, then a 0.5 s hold.
   Per-frame 2D degradations (harness ``degrade.py``): signal-dependent noise (sigma 2), motion blur proportional to
   the angular speed (1/60 s shutter), a camera-shake burst (frames 20-25: 9 px motion blur), and a hand occluding
   the mouth for 0.5 s (frames 30-44). Encoded with libx264 (CRF 23, yuv420p) by ffmpeg.
2. ``warp_video``: a *2D-warped* animation of one still synthetic face (StyleGAN image from data/dev_faces):
   piecewise-affine warp of the landmark mesh towards a rotated canonical face (pseudo yaw +-25 deg) plus
   global similarity jitter. LABELLED SYNTHETIC: it is not a real head turn (no parallax/occlusion physics); it only
   exercises decoding, tracking, expression/sharpness metrics and selection on photographic texture.

Run:  python -m aesthetica.video._dev_synth head_turn --identity base
      python -m aesthetica.video._dev_synth long --identity base --minutes 2
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "validation" / "out" / "multiview_dev"
DEV_IDS = ("base", "id01", "id02", "id03")
FPS = 30
BASE_VIEW = {"W": 720, "H": 1280, "f35": 26, "dist": 0.45, "light": {"az": 20, "el": 25}, "key_I": 2.0, "amb_I": 0.6,
             "shadow_radius": 2}


def trajectory(n: int = 360, fps: int = FPS) -> list[dict]:
    out = []
    for k in range(n):
        t = k / fps
        if t < 1.5:
            yaw = 1.0 * math.sin(2 * math.pi * t / 1.3)
        elif t < 11.5:
            yaw = 60.0 * math.sin(2 * math.pi * (t - 1.5) / 10.0)
        else:
            yaw = 0.0
        pitch = 4.0 * math.sin(2 * math.pi * t / 5.0)
        roll = 1.5 * math.sin(2 * math.pi * t / 7.0)
        out.append({"k": k, "t": t, "yaw": yaw, "pitch": pitch, "roll": roll})
    return out


def _sys_path():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))


def render_head_turn(identity: str = "base", n: int = 360, crf: int = 23, force: bool = False) -> Path:
    if identity not in DEV_IDS:
        raise ValueError("development identities only")
    _sys_path()
    import cv2
    from validation.harness.render import Renderer
    from validation.harness.gt_landmarks import load_definition, gt_for_view
    from validation.harness import degrade

    d = OUT / "head_turn" / identity
    fr = d / "frames"
    fr.mkdir(parents=True, exist_ok=True)
    traj = trajectory(n)
    gtdef = load_definition(identity)
    t0 = time.time()
    todo = [s for s in traj if force or not (fr / f"r{s['k']:04d}.json").exists()]
    if todo:
        with Renderer() as r:
            for s in todo:
                view = dict(BASE_VIEW, yaw=s["yaw"], pitch=s["pitch"], roll=s["roll"], identity=identity)
                r.render(view, str(fr / f"r{s['k']:04d}.png"))
    t_render = time.time() - t0
    # degradations + GT
    uv_all, vis_all = [], []
    deg = d / "degraded"
    deg.mkdir(exist_ok=True)
    for i, s in enumerate(traj):
        k = s["k"]
        side = json.loads((fr / f"r{k:04d}.json").read_text())
        g = gt_for_view(side, gtdef, identity)
        uv_all.append(g["uv"])
        vis_all.append(g["vis_class"])
        rgb = cv2.cvtColor(cv2.imread(str(fr / f"r{k:04d}.png")), cv2.COLOR_BGR2RGB)
        ctx = degrade.make_ctx(rgb, g["uv"])
        # angular speed (deg/s) -> motion blur over a 1/60 s shutter: nose tip ~0.1 m from the pivot
        if 0 < i < n - 1:
            dyaw = (traj[i + 1]["yaw"] - traj[i - 1]["yaw"]) * FPS / 2
        else:
            dyaw = 0.0
        fpx = side["intrinsics"]["fx"]
        blur_px = abs(math.radians(dyaw) / 60.0 * 0.10) * fpx / BASE_VIEW["dist"]
        ops = [{"op": "noise", "sigma": 2.0}]
        if 20 <= k <= 25:
            ops.append({"op": "motion_blur", "length": 9, "angle": 20})
        elif blur_px >= 1.0:
            ops.append({"op": "motion_blur", "length": blur_px, "angle": 0})
        if 30 <= k <= 44:
            ops.append({"op": "hand", "where": "mouth", "size": 1.0, "angle": 0})
        img, ctx = degrade.apply_chain(rgb, ops, ctx, seed=1000 + k)
        cv2.imwrite(str(deg / f"d{k:04d}.png"), cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    np.savez_compressed(d / "gt_frames.npz", uv=np.stack(uv_all).astype(np.float32), vis_class=np.stack(vis_all),
                        yaw=np.array([s["yaw"] for s in traj]), pitch=np.array([s["pitch"] for s in traj]),
                        roll=np.array([s["roll"] for s in traj]), t=np.array([s["t"] for s in traj]),
                        p_head_m=gtdef["p_head_m"], stable_core=gtdef["stable_core"],
                        occluded_frames=np.arange(30, 45), shake_frames=np.arange(20, 26))
    mp4 = d / f"head_turn_{identity}.mp4"
    cmd = ["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS), "-i", str(deg / "d%04d.png"), "-c:v", "libx264",
           "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p", "-g", "60", str(mp4)]
    subprocess.run(cmd, check=True)
    meta = {"identity": identity, "n_frames": n, "fps": FPS, "view": BASE_VIEW, "render_seconds": t_render,
            "trajectory": "see aesthetica.video._dev_synth.trajectory", "crf": crf, "gop": 60,
            "occluded_frames": [30, 44], "shake_frames": [20, 25]}
    (d / "meta.json").write_text(json.dumps(meta, indent=1))
    return mp4


def make_long(identity: str = "base", minutes: float = 2.0, height: int = 1920) -> Path:
    """Long benchmark clip: the head-turn sequence ping-ponged with static holds up to ``minutes``, upscaled to a
    1080x1920 portrait stream (phone-like), libx264 CRF 23, GOP 60."""
    d = OUT / "head_turn" / identity
    src = d / f"head_turn_{identity}.mp4"
    if not src.exists():
        render_head_turn(identity)
    out = d / f"long_{identity}_{minutes:g}min_{height}p.mp4"
    reps = max(1, int(math.ceil(minutes * 60 / 12.0)))
    lst = d / "concat.txt"
    lst.write_text("".join(f"file '{src.name}'\n" for _ in range(reps)))
    w = int(round(height * 9 / 16 / 2)) * 2
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-t", str(minutes * 60),
           "-vf", f"scale={w}:{height}:flags=bicubic", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
           "-pix_fmt", "yuv420p", "-g", "60", str(out)]
    subprocess.run(cmd, check=True, cwd=str(d))
    return out


def warp_video(src_image: Path, out_dir: Path, n: int = 150, seed: int = 0) -> Path:
    """2D-warp animation of a still face (pseudo head turn). LABELLED SYNTHETIC (see module docstring)."""
    import cv2
    from aesthetica.io import load_image
    from aesthetica.detect import detect_faces
    from aesthetica.detect.topology import CANONICAL_CM
    from aesthetica.geometry.shape import umeyama

    out_dir.mkdir(parents=True, exist_ok=True)
    img = load_image(str(src_image), "warp_src")
    face = detect_faces(img, tta=1)[0]
    L = face.landmarks[:468, :2]
    C = CANONICAL_CM[:, :2] * np.array([1.0, -1.0])
    rng = np.random.default_rng(seed)
    H, W = img.rgb.shape[:2]
    frames = []
    # hull-based background points keep the image border fixed
    border = np.array([[0, 0], [W - 1, 0], [0, H - 1], [W - 1, H - 1], [W / 2, 0], [W / 2, H - 1], [0, H / 2], [W - 1, H / 2]], float)
    src_pts = np.vstack([L, border])
    import scipy.spatial
    dtri = scipy.spatial.Delaunay(src_pts).simplices
    s, R, t = umeyama(np.c_[C, np.zeros(len(C))], np.c_[L, np.zeros(len(L))])
    for k in range(n):
        tt = k / FPS
        yaw = 25.0 * math.sin(2 * math.pi * tt / 5.0)
        a = math.radians(yaw)
        Ry = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
        P3 = CANONICAL_CM * np.array([1.0, -1.0, -1.0])
        Q = (Ry @ P3.T).T[:, :2]
        Q0 = P3[:, :2]
        disp = (Q - Q0) * s  # displacement of the canonical face, in image px
        dst_face = L + disp
        jit = rng.normal(0, 0.8, 2) + np.array([3.0 * math.sin(tt), 2.0 * math.cos(0.7 * tt)])
        dst = np.vstack([dst_face + jit, border])
        out = np.zeros_like(img.rgb)
        for tri in dtri:
            s_t = src_pts[tri].astype(np.float32)
            d_t = dst[tri].astype(np.float32)
            M = cv2.getAffineTransform(s_t, d_t)
            x0, y0 = np.floor(d_t.min(0)).astype(int)
            x1, y1 = np.ceil(d_t.max(0)).astype(int)
            x0, y0 = max(x0, 0), max(y0, 0)
            x1, y1 = min(x1, W), min(y1, H)
            if x1 <= x0 or y1 <= y0:
                continue
            M2 = M.copy()
            M2[:, 2] -= [x0, y0]
            patch = cv2.warpAffine(img.rgb, M2, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            mask = np.zeros((y1 - y0, x1 - x0), np.uint8)
            cv2.fillConvexPoly(mask, np.round(d_t - [x0, y0]).astype(np.int32), 1)
            out[y0:y1, x0:x1][mask > 0] = patch[mask > 0]
        frames.append(out)
    fdir = out_dir / "frames"
    fdir.mkdir(exist_ok=True)
    for k, f in enumerate(frames):
        cv2.imwrite(str(fdir / f"w{k:04d}.png"), cv2.cvtColor(f, cv2.COLOR_RGB2BGR))
    mp4 = out_dir / "warp_synthetic.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS), "-i", str(fdir / "w%04d.png"), "-c:v", "libx264",
                    "-crf", "23", "-pix_fmt", "yuv420p", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", str(mp4)], check=True)
    shutil.rmtree(fdir)
    (out_dir / "LABEL.txt").write_text("SYNTHETIC 2D-WARP ANIMATION of a single still (StyleGAN) face: pseudo head turn, "
                                       "not a real 3D head rotation. Development benchmark only.\n")
    return mp4


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["head_turn", "long", "warp"])
    ap.add_argument("--identity", default="base")
    ap.add_argument("--minutes", type=float, default=2.0)
    ap.add_argument("--src", default=str(ROOT / "data" / "dev_faces" / "tpdne_1.jpg"))
    a = ap.parse_args(argv)
    if a.what == "head_turn":
        print(render_head_turn(a.identity))
    elif a.what == "long":
        print(make_long(a.identity, a.minutes))
    else:
        print(warp_video(Path(a.src), OUT / "warp"))


if __name__ == "__main__":
    main()
