"""Showcase grids for research/simulation/showcase/ - ONLY synthetic StyleGAN faces (data/dev_faces, MIT-tagged) and
validation-harness DEV renders of the CC-BY 3.0 head scan (Lee Perry-Smith / Infinite-Realities; attribution in
validation/harness/assets/ATTRIBUTION.md). Every simulated tile carries a SIMULATION badge.

    .venv/bin/python research/simulation/make_showcase.py --work <dir with analysis dirs from bench_simulate.py>
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "research" / "simulation"))
OUT = ROOT / "research" / "simulation" / "showcase"


def tile(img: np.ndarray, box_rel, size: int, text: str | None):
    import cv2
    from aesthetica.simulate.label import draw_badge
    H, W = img.shape[:2]
    x0, y0, x1, y1 = box_rel
    c = img[int(y0 * H):int(y1 * H), int(x0 * W):int(x1 * W)]
    c = cv2.resize(c, (size, int(size * c.shape[0] / c.shape[1])), interpolation=cv2.INTER_AREA)
    if text == "ORIGINAL":
        return draw_badge(c, "top_left", 0.9, None, text="ORIGINAL")
    return draw_badge(c, "bottom_right", 0.9, text) if text is not None else draw_badge(c, "bottom_right", 0.9)


def caption(img: np.ndarray, text: str) -> np.ndarray:
    from PIL import Image, ImageDraw
    from aesthetica.simulate.label import _font
    im = Image.fromarray(np.vstack([img, np.full((26, img.shape[1], 3), 255, np.uint8)]))
    ImageDraw.Draw(im).text((6, img.shape[0] + 4), text, font=_font(15), fill=(20, 20, 20))
    return np.asarray(im)


def grid(rows, path):
    import cv2
    w = max(sum(t.shape[1] for t in r) + 4 * (len(r) - 1) for r in rows)
    out = []
    for r in rows:
        h = max(t.shape[0] for t in r)
        pad = [np.pad(t, ((0, h - t.shape[0]), (0, 0), (0, 0)), constant_values=255) for t in r]
        row = np.hstack(sum([[t, np.full((h, 4, 3), 255, np.uint8)] for t in pad], [])[:-1])
        out.append(np.pad(row, ((0, 4), (0, w - row.shape[1]), (0, 0)), constant_values=255))
    cv2.imwrite(str(path), cv2.cvtColor(np.vstack(out), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 86])


def main():
    from PIL import Image
    from aesthetica.io import load_image
    from aesthetica.simulate import simulate
    from bench_simulate import FACES, RENDERS, make_analysis
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--only", nargs="*", default=None)
    args = ap.parse_args()
    work = Path(args.work)

    def want(n):
        return args.only is None or n in args.only
    OUT.mkdir(parents=True, exist_ok=True)
    faces = {k: v for k, v in FACES.items() if v[2]}
    for k, h in RENDERS.items():
        faces[k] = (ROOT / "validation/renders/dev/base" / f"{h}.png", {"render"}, True)
    d = {k: make_analysis(work, k, v[0]) for k, v in faces.items() if v[0].exists()}

    def orig(k):
        return load_image(str(next(iter((d[k] / "inputs").glob("*.*[gG]"))))).rgb

    def sim(k, kind, params):
        r = simulate(str(d[k]), "img0", kind, dict(params))
        return np.asarray(Image.open(r["path"]).convert("RGB"))

    S = 300
    head = (0.08, 0.0, 0.92, 0.9)
    # 1 hair colour
    rows = []
    if not want("hair_colour"):
        rows = None
    for k in (("tpdne_1", "tpdne_144", "tpdne_3", "tpdne_5") if rows is not None else ()):
        r = [caption(tile(orig(k), head, S, "ORIGINAL"), k)]
        for pr in ("dark_brown", "copper", "ash_blonde", "salt_and_pepper"):
            r.append(caption(tile(sim(k, "hair_colour", {"preset": pr}), head, S, None), pr))
        rows.append(r)
    if rows:
        grid(rows, OUT / "hair_colour.jpg")
    eyes = (0.12, 0.22, 0.88, 0.62)
    low = (0.15, 0.4, 0.85, 0.98)
    k = "tpdne_13"
    br = (0.12, 0.25, 0.88, 0.5)
    lips = (0.25, 0.55, 0.75, 0.85)
    face = (0.15, 0.15, 0.85, 0.95)
    if not want("glasses"):
        pass
    else:
        _glasses(d, sim, tile, caption, grid, eyes, S)
    if want("facial_hair"):
        _facial(d, sim, orig, tile, caption, grid, low, S)
    if want("brows_makeup"):
        _brows(d, sim, orig, tile, caption, grid, br, lips, S)
    if want("educational_warps"):
        _warps(d, sim, orig, tile, caption, grid, face)
    if want("limitations"):
        _limits(d, sim, tile, caption, grid, head, S)
    print("written", sorted(p.name for p in OUT.glob("*.jpg")))


def _glasses(d, sim, tile, caption, grid, eyes, S):
    from PIL import Image
    from aesthetica.simulate import simulate
    # 2 glasses: pose series on renders + faces
    rows = [[caption(tile(sim(k, "glasses", pr), (0.2, 0.15, 0.8, 0.65), S, None), f"{k} {pr['style']}")
             for k, pr in (("r_yaw10", {"style": "rectangular"}), ("r_yaw20", {"style": "wayfarer", "frame_color": "tortoise"}),
                           ("r_yaw30", {"style": "aviator", "lens_tint": "green"}), ("r_yaw40", {"style": "square"}),
                           ("r_yaw-30", {"style": "browline", "frame_color": "havana"})) if k in d]]
    rows.append([caption(tile(sim(k, "glasses", pr), eyes, S, None), f"{k} {pr['style']}")
                 for k, pr in (("tpdne_13", {"style": "oval", "frame_color": "navy"}),
                               ("tpdne_1", {"style": "cat_eye", "frame_color": "black"}),
                               ("tpdne_3", {"style": "rimless"}), ("tpdne_5", {"style": "round", "frame_color": "gold"}),
                               ("tpdne_9508", {"style": "wayfarer", "lens_tint": "grey"}))])
    r = simulate(str(d["tpdne_5"]), "img0", "glasses", {"style": "rectangular", "fit_overlay": True})
    rows.append([caption(tile(np.asarray(Image.open(r["fit_path"]).convert("RGB")), (0, 0, 1, 0.75), 2 * S, None),
                         "fit guidance overlay")])
    grid(rows, OUT / "glasses.jpg")


def _facial(d, sim, orig, tile, caption, grid, low, S):
    k = "tpdne_13"
    rows = [[caption(tile(orig(k), low, S, "ORIGINAL"), k)] +
            [caption(tile(sim(k, "facial_hair", {"style": s}), low, S, None), s)
             for s in ("light_stubble", "heavy_stubble", "short_beard", "goatee")]]
    rows.append([caption(tile(orig("tpdne_9508"), low, S, "ORIGINAL"), "tpdne_9508"),
                 caption(tile(sim("tpdne_9508", "facial_hair", {"style": "short_beard"}), low, S, None), "short_beard"),
                 caption(tile(orig("tpdne_5"), low, S, "ORIGINAL"), "tpdne_5"),
                 caption(tile(sim("tpdne_5", "facial_hair", {"style": "clean_shaven"}), low, S, None), "clean_shaven"),
                 caption(tile(sim("r_yaw20", "facial_hair", {"style": "short_beard"}), (0.2, 0.3, 0.8, 0.8), S, None),
                         "render yaw 20 short_beard")])
    grid(rows, OUT / "facial_hair.jpg")


def _brows(d, sim, orig, tile, caption, grid, br, lips, S):
    rows = [[caption(tile(orig("tpdne_9619"), br, S + 60, "ORIGINAL"), "tpdne_9619"),
             caption(tile(sim("tpdne_9619", "brows", {"thickness_delta": 0.7}), br, S + 60, None), "fuller"),
             caption(tile(sim("tpdne_9619", "brows", {"tail_extension_mm": 5, "fill": 0.7, "arch_lift_mm": 1.5}), br,
                          S + 60, None), "tail + arch"),
             caption(tile(sim("tpdne_13", "brows", {"thickness_delta": -0.8}), br, S + 60, None), "tpdne_13 thinner")]]
    rows.append([caption(tile(orig("tpdne_1"), lips, S + 60, "ORIGINAL"), "tpdne_1"),
                 caption(tile(sim("tpdne_1", "makeup", {"lip_tint": "berry", "lip_strength": 0.6}), lips, S + 60, None),
                         "lip tint berry"),
                 caption(tile(orig("tpdne_55"), (0.15, 0.3, 0.85, 0.6), S + 60, "ORIGINAL"), "tpdne_55"),
                 caption(tile(sim("tpdne_55", "makeup", {"under_eye_strength": 0.7}), (0.15, 0.3, 0.85, 0.6), S + 60,
                              None), "under-eye correction")])
    grid(rows, OUT / "brows_makeup.jpg")


def _warps(d, sim, orig, tile, caption, grid, face):
    rows = [[caption(tile(orig("tpdne_5"), face, 260, "ORIGINAL"), "tpdne_5")]]
    for f, a in (("jaw_width", 0.08), ("nose_width", -0.1), ("lip_fullness", 0.25), ("eye_spacing", 0.06),
                 ("chin_projection", 0.1)):
        rows[0].append(caption(tile(sim("tpdne_5", "geometry_warp", {"feature": f, "amount": a, "compare": False}),
                                    face, 260, "EDUCATIONAL"), f"{f} {a:+.0%}"))
    grid(rows, OUT / "educational_warps.jpg")


def _limits(d, sim, tile, caption, grid, head, S):
    from aesthetica.simulate.errors import SimulationParamError
    items = (("tpdne_6765", "hair_colour", {"preset": "golden_blonde"}, "2nd person's hair recoloured; flat blonde"),
             ("tpdne_9508", "hair_colour", {"preset": "auburn"}, "very short coily hair: tints scalp"),
             ("tpdne_9619", "hair_colour", {"preset": "dark_brown"}, "bald scalp: only side hair"),
             ("tpdne_3", "hairstyle", {"top_volume_mm": 6, "side_volume_mm": 4}, "hairstyle volume: subtle"))
    row = []
    for k, kind, pr, cap in items:
        try:
            row.append(caption(tile(sim(k, kind, pr), head, S, None), cap))
        except SimulationParamError as e:
            print("skip", k, kind, e)
    grid([row], OUT / "limitations.jpg")


if __name__ == "__main__":
    main()
