#!/usr/bin/env python3
"""
T6 Photography & Optics -- DERIVED sensitivity simulation (not empirical data).

Projects the MediaPipe canonical face model (a single generic average face,
units cm, Apache-2.0, file canonical_face_model.obj copied from
https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/modules/face_geometry/data/canonical_face_model.obj)
through an ideal pinhole camera and reports how common 2D facial ratios/angles
change with:
  (1) camera-to-nose-tip distance (perspective), relative to orthographic projection;
  (2) head yaw / pitch / roll (at 1.5 m and orthographic);
  (3) off-axis position of the face in a wide-angle frame (perspective "anamorphosis").

LIMITATIONS (read before using numbers):
  * One generic mesh, fixed vertices. Real detectors track the *occluding contour*
    (silhouette) for face-outline landmarks; under close-range perspective and yaw
    the silhouette slides over the surface, which this fixed-vertex model ignores.
    Contour/width results are therefore first-order approximations.
  * Landmark index choices are proxies for anthropometric points (see LMK below).
  * All outputs are DERIVED and must be validated with the 3D head-scan renders.

Usage:  python3 sensitivity_sim.py [path/to/canonical_face_model.obj] > sensitivity_sim_output.txt
"""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OBJ = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "canonical_face_model.obj")

V = []
with open(OBJ) as fh:
    for line in fh:
        if line.startswith("v "):
            V.append([float(x) for x in line.split()[1:4]])
V = np.array(V) * 10.0  # cm -> mm ; +x = subject's left, +y = up, +z = toward camera

# Landmark proxies (MediaPipe face-mesh indices)
LMK = dict(
    nose_tip=1, glabella=168, nasion=6, forehead_top=10, subnasale=2, upper_lip=0,
    lower_lip=17, chin=152,
    r_eye_out=33, r_eye_in=133, l_eye_out=263, l_eye_in=362,
    r_lid_up=159, r_lid_low=145, l_lid_up=386, l_lid_low=374,
    r_contour=234, l_contour=454,          # face-outline at cheek level (bizygomatic proxy)
    r_jaw=172, l_jaw=397,                  # lower-jaw outline (gonial-region proxy)
    r_alar=64, l_alar=294,                 # alar (nose width) proxy
    r_mouth=61, l_mouth=291,
    r_brow=105, l_brow=334,                # mid-brow (upper brow margin) proxy
)


def rot(yaw=0.0, pitch=0.0, roll=0.0):
    """Head rotation in degrees. yaw>0: subject turns to their left (nose toward +x);
    pitch>0: chin DOWN (forehead toward camera); roll>0: head tilts toward subject's left shoulder."""
    y, p, r = (math.radians(a) for a in (yaw, pitch, roll))
    Ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    # chin-down: anterior (+z) points move down (-y): y' = y cos p - z sin p ; z' = y sin p + z cos p
    Rx = np.array([[1, 0, 0], [0, math.cos(p), -math.sin(p)], [0, math.sin(p), math.cos(p)]])
    Rz = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def project(P, dist_mm=None, offaxis_deg=0.0):
    """Pinhole projection. Camera on the +z axis looking toward -z, at distance dist_mm
    from the nose tip. dist_mm=None -> orthographic. offaxis_deg: the face is placed at a
    field angle `offaxis_deg` (horizontal) while still facing the camera centre (typical
    for a person looking at the lens but not centred in the frame); image plane fixed."""
    if dist_mm is None:
        return P[:, :2].copy()
    zc = P[LMK["nose_tip"], 2] + dist_mm         # camera z-position
    Q = P.copy()
    Q[:, 2] = zc - Q[:, 2]                        # depth along the line of sight (>0)
    if offaxis_deg:
        a = math.radians(offaxis_deg)
        # rotate the scene about the camera centre so the face sits at field angle a;
        # the face keeps facing the camera centre (rotation applied about camera).
        R = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
        Q = Q @ R.T
    return Q[:, :2] / Q[:, 2:3]                   # normalised image coords (f = 1)


def deroll(p):
    """Rotate 2D points so the line joining the two eye centres (mean of canthi) is horizontal.
    This is the standard 2D roll compensation; it removes in-plane rotation exactly."""
    rc = (p[LMK["r_eye_out"]] + p[LMK["r_eye_in"]]) / 2
    lc = (p[LMK["l_eye_out"]] + p[LMK["l_eye_in"]]) / 2
    v = lc - rc
    a = -math.atan2(v[1], v[0])
    R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    return p @ R.T


def measures(p, derolled=True):
    if derolled:
        p = deroll(p)
    d = lambda a, b: float(np.linalg.norm(p[LMK[a]] - p[LMK[b]]))
    def ang(a, b):  # angle (deg) of the vector a->b relative to image horizontal
        v = p[LMK[b]] - p[LMK[a]]
        return math.degrees(math.atan2(v[1], abs(v[0])))
    face_w = d("r_contour", "l_contour")
    m = {}
    m["alar_w / face_w (nose:cheek width)"] = d("r_alar", "l_alar") / face_w
    m["mouth_w / alar_w"] = d("r_mouth", "l_mouth") / d("r_alar", "l_alar")
    m["intercanthal / biocular"] = d("r_eye_in", "l_eye_in") / d("r_eye_out", "l_eye_out")
    m["jaw_w / face_w"] = d("r_jaw", "l_jaw") / face_w
    m["fWHR (face_w / glabella-upper_lip)"] = face_w / d("glabella", "upper_lip")
    m["face_w / face_h(top-chin)"] = face_w / d("forehead_top", "chin")
    up = d("forehead_top", "glabella"); mid = d("glabella", "subnasale"); low = d("subnasale", "chin")
    m["upper third / total"] = up / (up + mid + low)
    m["middle third / total"] = mid / (up + mid + low)
    m["lower third / total"] = low / (up + mid + low)
    m["nose length(nasion-subnasale) / face_h"] = d("nasion", "subnasale") / d("forehead_top", "chin")
    m["chin h(lower_lip-chin) / lower third"] = d("lower_lip", "chin") / low
    m["R eye aspect (h/w)"] = d("r_lid_up", "r_lid_low") / d("r_eye_out", "r_eye_in")
    m["R canthal tilt deg (in->out, + = outer higher)"] = ang("r_eye_in", "r_eye_out")
    m["L canthal tilt deg"] = ang("l_eye_in", "l_eye_out")
    m["R brow height above lat. canthus / biocular"] = (p[LMK["r_brow"], 1] - p[LMK["r_eye_out"], 1]) / d("r_eye_out", "l_eye_out")
    m["R/L half-face width asymmetry (R-L)/mean"] = (
        abs(p[LMK["nose_tip"], 0] - p[LMK["r_contour"], 0]) - abs(p[LMK["l_contour"], 0] - p[LMK["nose_tip"], 0])
    ) / (face_w / 2)
    return m


def fmt_change(name, base, val):
    if "deg" in name:
        return f"{val - base:+7.2f} deg"
    if "asymmetry" in name:
        return f"{(val - base) * 100:+7.2f} pp"
    return f"{(val / base - 1) * 100:+7.2f} %"


def main():
    print("# DERIVED sensitivity simulation on MediaPipe canonical face (generic mesh) -- see docstring caveats")
    print("# All measures computed AFTER 2D roll compensation (eye-centre line rotated to horizontal),")
    print("# except the extra block at the end which shows raw image-horizontal canthal tilt under roll.")
    base = measures(project(V, None))
    print("\n## Orthographic baseline values")
    for k, v in base.items():
        print(f"  {k:48s} {v:8.4f}")

    print("\n## (1) Perspective: change vs orthographic as a function of camera-to-nose-tip distance")
    dists = [250, 300, 400, 500, 750, 1000, 1500, 2000, 3000, 5000]
    print("  measure".ljust(50) + "".join(f"{d/1000:>9.2f}m" for d in dists))
    rows = {k: [] for k in base}
    for D in dists:
        m = measures(project(V, D))
        for k in base:
            rows[k].append(fmt_change(k, base[k], m[k]).replace(" %", "%").replace(" deg", "d").replace(" pp", "pp"))
    for k, vals in rows.items():
        print("  " + k.ljust(48) + "".join(f"{v:>10s}" for v in vals))

    for label, D in (("orthographic", None), ("1.5 m perspective", 1500)):
        b = measures(project(V, D))
        for axis in ("yaw", "pitch", "roll"):
            angles = [-15, -10, -5, 5, 10, 15]
            print(f"\n## (2) Head {axis} ({label}); change vs frontal at same distance")
            print("  measure".ljust(50) + "".join(f"{a:>9d}d" for a in angles))
            for k in base:
                vals = []
                for a in angles:
                    R = rot(**{axis: a})
                    P = V @ R.T
                    m = measures(project(P, D))
                    vals.append(fmt_change(k, b[k], m[k]).replace(" %", "%").replace(" deg", "d").replace(" pp", "pp"))
                print("  " + k.ljust(48) + "".join(f"{v:>10s}" for v in vals))

    print("\n## (2b) Roll WITHOUT 2D roll compensation (raw image horizontal), orthographic")
    for a in (-10, -5, 5, 10):
        P = V @ rot(roll=a).T
        m = measures(project(P, None), derolled=False)
        b0 = measures(project(V, None), derolled=False)
        print(f"  roll {a:+3d} deg: R canthal tilt change {m['R canthal tilt deg (in->out, + = outer higher)'] - b0['R canthal tilt deg (in->out, + = outer higher)']:+6.2f} deg, "
              f"L {m['L canthal tilt deg'] - b0['L canthal tilt deg']:+6.2f} deg, half-face asym change {(m['R/L half-face width asymmetry (R-L)/mean'] - b0['R/L half-face width asymmetry (R-L)/mean'])*100:+6.2f} pp")

    print("\n## (3) Off-axis placement in frame (face looks at camera; pinhole, no lens distortion), 0.4 m")
    b = measures(project(V, 400, 0.0))
    for a in (10, 20, 30, 40):
        m = measures(project(V, 400, a))
        fw = m["face_w / face_h(top-chin)"] / b["face_w / face_h(top-chin)"] - 1
        print(f"  field angle {a:2d} deg: face width/height change {fw*100:+6.2f}%  (analytic small-object radial stretch 1/cos = {1/math.cos(math.radians(a)):.4f})")


if __name__ == "__main__":
    main()
