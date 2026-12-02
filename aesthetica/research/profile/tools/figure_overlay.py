"""Annotated overlay of a ProfileResult (silhouette, landmarks with 2-SD ellipses, E-line, S-line, facial line).

    python research/profile/tools/figure_overlay.py IMAGE OUT.jpg [--tta 3]

Only use CC-BY renders (e.g. research/profile/fixtures/render_base_yaw90.jpg) for figures that are committed;
never write dataset photos (data/) into tracked folders.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "engine"))


def draw(img_rgb, res, scale=2):
    vis = cv2.resize(img_rgb[..., ::-1].copy(), None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    sh = 4

    def P(xy):
        return tuple(int(round(v * scale * (1 << sh))) for v in xy)

    A = res.silhouette_px
    if len(A):
        cv2.polylines(vis, [np.round(A * scale * (1 << sh)).astype(np.int32)], False, (0, 200, 255), 1, cv2.LINE_AA, sh)
    L = {k: v.xy for k, v in res.landmarks.items() if v.xy is not None}

    def line(a, b, col):
        if a in L and b in L:
            p, q = np.asarray(L[a]), np.asarray(L[b])
            d = q - p
            cv2.line(vis, P(p - 0.15 * d), P(q + 0.15 * d), col, 1, cv2.LINE_AA, sh)
    line("prn", "pg", (60, 220, 60))        # E-line
    line("n", "pg", (200, 120, 255))        # facial line (pitch prior)
    for k, v in res.landmarks.items():
        if v.xy is None:
            continue
        c = P(v.xy)
        sd = v.sd_px if v.sd_px is not None else np.zeros(2)
        ax = (max(1, int(2 * sd[0] * scale * (1 << sh))), max(1, int(2 * sd[1] * scale * (1 << sh))))
        cv2.ellipse(vis, c, ax, 0, 0, 360, (0, 0, 255), 1, cv2.LINE_AA, sh)
        cv2.circle(vis, c, 2 << sh, (0, 0, 255), -1, cv2.LINE_AA, sh)
        cv2.putText(vis, k, (c[0] // (1 << sh) + 6, c[1] // (1 << sh) + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.42,
                    (255, 255, 255), 1, cv2.LINE_AA)
    y = 20
    for mid in ("facial_convexity_angle_deg", "nasofrontal_angle_deg", "nasolabial_angle_deg", "mentolabial_angle_deg",
                "cervicomental_angle", "e_line_upper_lip_ratio", "e_line_lower_lip_ratio"):
        m = res.measurement(mid)
        if m is None:
            continue
        txt = f"{mid}: " + ("n/m" if m.value is None else f"{m.value:.1f} +/- {m.sd or 0:.1f} ({m.reliability})")
        _label(vis, txt, (8, y))
        y += 18
    txt = f"facing {res.facing}  pitch {res.head_pitch.get('deg', 0):.1f} +/- {res.head_pitch.get('sd', 0):.1f} deg  status {res.status}"
    _label(vis, txt, (8, y + 4))
    return vis


def _label(vis, txt, org):
    (w, h), b = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)
    cv2.rectangle(vis, (org[0] - 2, org[1] - h - 3), (org[0] + w + 2, org[1] + b), (255, 255, 255), -1)
    cv2.putText(vis, txt, org, cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 0, 0), 1, cv2.LINE_AA)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("out")
    ap.add_argument("--tta", type=int, default=3)
    ap.add_argument("--scale", type=float, default=1.5)
    a = ap.parse_args()
    from aesthetica.io import load_image
    from aesthetica.profile import analyze_profile
    img = load_image(a.image)
    res = analyze_profile(img, options={"tta": a.tta})
    cv2.imwrite(a.out, draw(img.rgb, res, a.scale), [cv2.IMWRITE_JPEG_QUALITY, 90])
    print(res.status, res.facing, res.reasons[:3])
