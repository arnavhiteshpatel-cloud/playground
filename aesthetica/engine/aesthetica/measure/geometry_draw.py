"""Drawing geometry for measurements: what to draw on the (primary) input image for one MeasurementResult.

The geometry is derived from the SAME constructions the formula uses (landmark_map constructions resolved in the
aligned frame - e.g. the widest face-oval pair, the brow contour interpolated at the pupil - mapped back to original
image pixels), never re-approximated. Output (JSON-ready, <= ~20 points):

    {"type": "distance" | "angle" | "ratio" | "polyline" | "symmetry",
     "input_id": str, "frame": "image_px",
     "points": [[x, y], ...], "point_ids": [landmark id | "mp:<index>" | helper id, ...],
     "segments": [[i, j], ...], "labels": [label per segment],
     "angle_vertex": k | [k, ...] | None,
     "reference": {"kind": "transverse_axis" | "facial_midline" | "facial_vertical", "points": [[x, y], [x, y]]} | None,
     "note": str | None}

Helper point ids (not anatomical landmarks): "midline_top"/"midline_bottom" (facial midline), "axis_a"/"axis_b"
(facial transverse axis through the eyes). For 3D / profile quantities computed from a frontal photo the points are
the image projections of the landmarks involved (the angle itself lives in the sagittal plane: see "note").
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from . import topology as topo
from .landmarks import FaceFrame

MAX_POINTS = 20


def _left(p):
    if isinstance(p, str):
        return p[:-2] + "_l" if p.endswith("_r") else p
    return [_left(q) for q in p]


class _G:
    def __init__(self, F: FaceFrame):
        self.F = F
        self.pts: list = []
        self.ids: list = []
        self.seg: list = []
        self.lab: list = []
        self.vertex = []
        self.ref = None

    def pt(self, p) -> int:
        """Add an anatomical landmark (id) or composite (list of ids -> their mean) and return its index."""
        pid = p if isinstance(p, str) else "mean(" + ",".join(p) + ")"
        if pid in self.ids:
            return self.ids.index(pid)
        if isinstance(p, str):
            xy = self.F.raw_point(p)[0, :2]
        else:
            xy = np.mean([self.F.raw_point(q)[0, :2] for q in p], axis=0)
        self.pts.append([float(xy[0]), float(xy[1])])
        self.ids.append(pid)
        return len(self.pts) - 1

    def raw_index(self, i: int) -> int:
        pid = f"mp:{int(i)}"
        if pid in self.ids:
            return self.ids.index(pid)
        xy = self.F._raw[0, int(i), :2]
        self.pts.append([float(xy[0]), float(xy[1])])
        self.ids.append(pid)
        return len(self.pts) - 1

    def aligned(self, pid: str, a: np.ndarray) -> int:
        xy = self.F.to_raw(np.asarray(a, dtype=np.float64).reshape(1, 3))[0, :2]
        self.pts.append([float(xy[0]), float(xy[1])])
        self.ids.append(pid)
        return len(self.pts) - 1

    def line(self, a, b, label: str = ""):
        i, j = self.pt(a), self.pt(b)
        self.seg.append([i, j])
        self.lab.append(label)
        return i, j

    def length(self, spec, label: str):
        if isinstance(spec, dict):
            a, b = spec["pts"]
            self.line(a, b, label)
            if spec.get("bilateral"):
                self.line(_left(a), _left(b), label + " (left)")
        else:
            a, b = spec
            self.line(a, b, label)

    def midline(self):
        """Facial midline (x = mean of all bilateral-pair midpoints in the aligned frame) from forehead to menton."""
        L = self.F.L[0]
        r = np.array(topo.BILATERAL_RIGHT_ALL)
        mx = float(np.mean(0.5 * (L[r, 0] + L[topo.SYMMETRY_PERM[r], 0])))
        ya, yb = float(L[10, 1]), float(L[152, 1])
        za = float(np.mean(L[:468, 2]))
        i = self.aligned("midline_top", [mx, ya, za])
        j = self.aligned("midline_bottom", [mx, yb, za])
        self.ref = {"kind": "facial_midline", "points": [self.pts[i], self.pts[j]]}
        return i, j

    def transverse_axis(self):
        """Facial transverse axis (aligned x direction) through the eye-fissure centres."""
        er = np.mean([self.F("en_r")[0], self.F("ex_r")[0]], axis=0)
        el = np.mean([self.F("en_l")[0], self.F("ex_l")[0]], axis=0)
        y = 0.5 * (er[1] + el[1])
        z = 0.5 * (er[2] + el[2])
        i = self.aligned("axis_a", [er[0], y, z])
        j = self.aligned("axis_b", [el[0], y, z])
        self.ref = {"kind": "transverse_axis", "points": [self.pts[i], self.pts[j]]}

    def out(self, typ: str, input_id: Optional[str], note: Optional[str] = None) -> dict:
        v = self.vertex if self.vertex else None
        if isinstance(v, list) and len(v) == 1:
            v = v[0]
        pts = self.pts[:MAX_POINTS]
        return {"type": typ, "input_id": input_id, "frame": "image_px", "points": pts, "point_ids": self.ids[:len(pts)],
                "segments": [s for s in self.seg if max(s) < len(pts)], "labels": [l for s, l in zip(self.seg, self.lab) if max(s) < len(pts)],
                "angle_vertex": v, "reference": self.ref, "note": note}


def measurement_geometry(spec: dict, F: FaceFrame, input_id: Optional[str] = None) -> Optional[dict]:
    """Geometry for one registry measurement on frame F (raw image landmarks; kind 'image'). None when the
    measurement is not landmark based."""
    fn = spec.get("compute")
    p = dict(spec.get("compute_params") or {})
    g = _G(F)
    plane_note = None
    if spec.get("dims") == "3d":
        plane_note = "quantity measured in the sagittal plane (depth estimated); points are their image projections"
    try:
        if fn == "distance_mm":
            g.length({"pts": [p["a"], p["b"]], "axis": p.get("axis", "xy"), "bilateral": p.get("bilateral", False)}, "distance")
            return g.out("distance", input_id, f"component along {p.get('axis', 'xy')}" if p.get("axis", "xy") != "xy" else None)
        if fn in ("ratio", "proportion_of"):
            num = p.get("num", p.get("part"))
            den = p.get("den", p.get("whole"))
            g.length(num, "numerator")
            g.length(den, "denominator")
            return g.out("ratio", input_id)
        if fn == "angle_at":
            def one(a, v, b):
                g.line(v, a, "arm")
                g.line(v, b, "arm")
                g.vertex.append(g.pt(v))
            one(p["a"], p["vertex"], p["b"])
            if p.get("bilateral"):
                one(_left(p["a"]), _left(p["vertex"]), _left(p["b"]))
            return g.out("angle", input_id, plane_note)
        if fn == "line_angle_deg":
            g.line(p["a1"], p["b1"], "line 1")
            g.line(p["a2"], p["b2"], "line 2")
            return g.out("angle", input_id, plane_note)
        if fn == "bilateral_tilt_deg":
            g.line(p["medial"], p["lateral"], "right side")
            g.line(_left(p["medial"]), _left(p["lateral"]), "left side")
            g.transverse_axis()
            return g.out("angle", input_id, "inclination of each segment relative to the facial transverse axis (reference)")
        if fn == "eye_aspect_ratio":
            for s in ("r", "l"):
                g.line(f"ps_{s}", f"pi_{s}", "height")
                g.line(f"en_{s}", f"ex_{s}", "length")
            return g.out("ratio", input_id)
        if fn == "inferior_scleral_show":
            for s in ("r", "l"):
                g.line(f"pi_{s}", f"iris_inf_{s}", "lid-iris gap")
                g.line(f"iris_lat_{s}", f"iris_med_{s}", "iris diameter")
            return g.out("ratio", input_id)
        if fn == "vertical_gap_ratio":
            g.line(p["lower"], p["upper"], "vertical gap")
            if p.get("bilateral", True):
                g.line(_left(p["lower"]), _left(p["upper"]), "vertical gap (left)")
            g.length(list(p.get("normalizer", ("ex_r", "ex_l"))), "normaliser")
            return g.out("ratio", input_id)
        if fn == "brow_apex_position":
            for s in ("r", "l"):
                g.line(f"en_{s}", f"ex_{s}", "eye width")
                g.pt(f"sci_{s}")
            return g.out("ratio", input_id, "horizontal position of the brow apex between the canthi")
        if fn == "brow_thickness_ratio":
            for s in ("r", "l"):
                g.line(f"brow_up_at_pupil_{s}", f"brow_low_at_pupil_{s}", "brow thickness")
            g.line("ex_r", "ex_l", "normaliser")
            return g.out("ratio", input_id)
        if fn == "cupid_bow_depth_ratio":
            g.line("cph_r", "cph_l", "Cupid's bow peaks")
            g.line("ls", "sto", "upper vermilion height")
            return g.out("ratio", input_id)
        if fn == "face_width_level":
            right = [21, 162, 127, 234, 93, 132, 58, 172]
            left = list(topo.SYMMETRY_PERM[right])
            L = F.L[0]
            j = int(np.argmax(L[left, 0] - L[right, 0]))
            a, b = g.raw_index(right[j]), g.raw_index(left[j])
            g.seg.append([a, b])
            g.lab.append("widest face-oval pair")
            g.line(["en_r", "en_l"], ["ch_r", "ch_l"], "canthal level to mouth-corner level")
            return g.out("ratio", input_id)
        if fn == "e_line_distance_mm":
            g.line("prn", "pg", "E-line")
            g.pt(p["point"])
            return g.out("distance", input_id, plane_note)
        if fn == "nasal_tip_projection_ratio":
            g.line(["ac_r", "ac_l"], "prn", "tip projection")
            g.line("n", "prn", "nasal length")
            return g.out("ratio", input_id, plane_note)
        if fn == "procrustes_asymmetry":
            sub = p.get("subset", "all")
            from .defs import REGION_SUBSETS
            right = list(REGION_SUBSETS[sub]) if sub in REGION_SUBSETS else [33, 133, 70, 107, 129, 61, 234, 172, 93, 150]
            step = max(1, int(np.ceil(len(right) / 8)))
            for i in right[::step][:8]:
                a, b = g.raw_index(i), g.raw_index(int(topo.SYMMETRY_PERM[i]))
                g.seg.append([a, b])
                g.lab.append("bilateral pair")
            g.line("ex_r", "ex_l", "normaliser (biocular width)")
            g.midline()
            return g.out("symmetry", input_id, f"sampled bilateral pairs of the '{sub}' subset (all pairs enter the index)")
        if fn == "pair_height_difference":
            g.line(p["point_r"], _left(p["point_r"]), "left-right pair")
            g.line("ex_r", "ex_l", "normaliser (biocular width)")
            g.transverse_axis()
            return g.out("distance", input_id, "vertical difference relative to the facial transverse axis")
        if fn == "brow_height_difference":
            for s in ("r", "l"):
                g.line(f"sci_{s}", [f"en_{s}", f"ex_{s}"], "brow apex height above the eye")
            return g.out("distance", input_id)
        if fn == "midline_offset":
            g.pt(p["point"])
            g.line("ex_r", "ex_l", "normaliser (biocular width)")
            g.midline()
            return g.out("distance", input_id, "lateral offset from the facial midline")
        if fn == "axis_deviation_deg":
            g.line(p["top"], p["bottom"], "axis")
            g.midline()
            return g.out("angle", input_id, "deviation from the facial vertical (midline reference)")
        if fn == "hemiface_width_asymmetry":
            pr = p.get("point_r", "zy_r")
            g.pt(pr)
            g.pt(_left(pr))
            g.midline()
            return g.out("distance", input_id, "lateral distances of the pair from the facial midline")
        if fn == "vertical_offset_ratio":
            g.line(p["a"], p["b"], "vertical offset")
            g.length({"pts": list(p.get("normalizer", ("sn", "me"))), "axis": "y"}, "normaliser")
            return g.out("ratio", input_id)
    except Exception:   # a geometry must never break the measurement
        return None
    return None
