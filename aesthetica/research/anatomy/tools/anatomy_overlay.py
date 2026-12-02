"""Render anatomical-landmark overlays (registry/landmark_map.yaml resolved on MediaPipe landmarks).

Colour = fidelity (green good, yellow approximate, red poor); labels = Farkas-style ids; key construction lines.
usage: anatomy_overlay.py <image> <out.png> [--crop]
"""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "engine"))
import mp_util as m                                  # noqa: E402
from aesthetica.measure import FaceFrame, load_landmark_map   # noqa: E402

COL = {"good": (40, 200, 40), "approximate": (0, 200, 255), "poor": (40, 40, 230)}
LINES = [("zy_r", "zy_l"), ("go_r", "go_l"), ("al_r", "al_l"), ("ch_r", "ch_l"), ("en_r", "en_l"), ("ex_r", "en_r"), ("ex_l", "en_l"),
         ("n", "me"), ("g", "sn"), ("jaw_ramus_r", "go_r"), ("go_r", "jaw_body_r"), ("jaw_ramus_l", "go_l"), ("go_l", "jaw_body_l"),
         ("brow_med_r", "brow_lat_r"), ("brow_med_l", "brow_lat_l"), ("chin_lat_r", "me"), ("chin_lat_l", "me")]


def overlay(path, out, crop=True, title=None, landmarks=None, rgb=None):
    rgb = m.load_rgb(path) if rgb is None else rgb
    if landmarks is None:
        d = m.detect(rgb)
        if d is None:
            print("no face", path)
            return None
        landmarks = d["landmarks"]
    lmap = load_landmark_map()
    F = FaceFrame(landmarks, kind="image", lmap=lmap)
    P = {}
    for lid, spec in lmap.items():
        if spec["mediapipe_construction"]["type"] == "not_available" or lid == "ftop":
            continue
        P[lid] = (F.raw_point(lid)[0, :2], spec["fidelity"])
    img = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    x0, y0 = landmarks[:, :2].min(0)
    x1, y1 = landmarks[:, :2].max(0)
    pad = 0.12 * (x1 - x0)
    X0, Y0, X1, Y1 = [int(v) for v in (max(0, x0 - pad), max(0, y0 - pad), min(img.shape[1], x1 + pad), min(img.shape[0], y1 + pad))]
    if not crop:
        X0, Y0, X1, Y1 = 0, 0, img.shape[1], img.shape[0]
    S = 1100.0 / (X1 - X0)
    im = cv2.resize(img[Y0:Y1, X0:X1], None, fx=S, fy=S, interpolation=cv2.INTER_CUBIC)
    im = (0.75 * im).astype(np.uint8)
    tp = lambda p: (int((p[0] - X0) * S), int((p[1] - Y0) * S))
    for i in range(468):
        cv2.circle(im, tp(landmarks[i]), 1, (170, 170, 170), -1)
    for a, b in LINES:
        if a in P and b in P:
            cv2.line(im, tp(P[a][0]), tp(P[b][0]), (255, 200, 120), 1, cv2.LINE_AA)
    for lid, (p, fid) in P.items():
        c = COL.get(fid, (255, 255, 255))
        cv2.circle(im, tp(p), 4, c, -1, cv2.LINE_AA)
        cv2.putText(im, lid, (tp(p)[0] + 5, tp(p)[1] - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.38, c, 1, cv2.LINE_AA)
    y = 20
    for t in ([title] if title else []) + ["green=good  yellow=approximate  red=poor (registry/landmark_map.yaml)"]:
        cv2.putText(im, t, (8, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
        y += 20
    cv2.imwrite(str(out), im)
    return im


if __name__ == "__main__":
    overlay(sys.argv[1], sys.argv[2], crop="--nocrop" not in sys.argv)
