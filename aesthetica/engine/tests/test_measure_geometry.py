"""Per-measurement drawing geometry (Team 3): the drawn points are the landmarks the formula actually uses, in
original-image pixels."""
from __future__ import annotations

import numpy as np
import pytest

from aesthetica.measure import (FaceFrame, compute_all, load_landmark_map, measurement_geometry, measurement_specs)
from aesthetica.measure import defs
from aesthetica.measure.compute import _frame_kind

from test_measure_compute import IMG, NEUTRAL, make_face
from test_measure_formulas import canonical_face, rot2d

SKIP_FN = {"from_quality_metric", "not_available", "profile_silhouette_only", "shape_distance_from_reference"}
LMAP = load_landmark_map()


def _anat_ids(point_ids):
    out = set()
    for p in point_ids:
        if p.startswith("mean("):
            out |= set(p[5:-1].split(","))
        elif p in LMAP:
            out.add(p)
    return out


def _at_refs(lid):
    """Landmarks a contour_at construction reads internally (e.g. the pupil level for a brow point)."""
    c = (LMAP.get(lid) or {}).get("mediapipe_construction") or {}
    if c.get("type") == "contour_at":
        return {c["at"]} | _at_refs(c["at"])
    return set()


def _geometric_specs():
    return [s for s in measurement_specs() if s["compute"] not in SKIP_FN]


def _accessed(spec, L):
    F = FaceFrame(L, kind=_frame_kind(spec, "image"), mm_per_unit=1.0)
    try:
        getattr(defs, spec["compute"])(F, **(spec.get("compute_params") or {}))
    except Exception:
        return None
    return set(F.accessed)


@pytest.mark.parametrize("spec", _geometric_specs(), ids=lambda s: s["id"])
def test_geometry_points_are_the_landmarks_the_formula_uses(spec):
    L = rot2d(canonical_face(), 12.0)          # rolled face: drawing must still be in original image px
    acc = _accessed(spec, L)
    if acc is None:
        pytest.skip("formula not evaluable on the synthetic face (e.g. hairline)")
    F = FaceFrame(L, kind="image", mm_per_unit=1.0)
    g = measurement_geometry(spec, F, "t0")
    assert g is not None, "landmark-based measurement without geometry"
    assert g["frame"] == "image_px" and g["input_id"] == "t0"
    assert 2 <= len(g["points"]) <= 20 and len(g["point_ids"]) == len(g["points"])
    for i, j in g["segments"]:
        assert 0 <= i < len(g["points"]) and 0 <= j < len(g["points"])
    assert len(g["labels"]) == len(g["segments"])
    drawn = _anat_ids(g["point_ids"])
    # nothing drawn that the formula does not use ...
    assert drawn <= acc, f"drawn but not used: {sorted(drawn - acc)}"
    # ... and every landmark used is drawn (except internal levels of contour constructions)
    allowed = set().union(*[_at_refs(d) for d in drawn]) if drawn else set()
    assert acc - drawn <= allowed, f"used but not drawn: {sorted(acc - drawn - allowed)}"
    # coordinates: raw MediaPipe points exactly; anatomical points = their construction in image px
    for pid, xy in zip(g["point_ids"], g["points"]):
        if pid.startswith("mp:"):
            np.testing.assert_allclose(xy, L[int(pid[3:]), :2], atol=1e-9)
        elif pid in LMAP:
            c = LMAP[pid]["mediapipe_construction"]
            if c["type"] == "index":
                np.testing.assert_allclose(xy, L[c["index"], :2], atol=1e-6)
            elif c["type"] in ("midpoint", "mean"):
                np.testing.assert_allclose(xy, L[c["indices"], :2].mean(axis=0), atol=1e-6)
            else:   # data-dependent choice made in the aligned frame: one of its candidate points or between them
                cand = L[F.indices_for(pid), :2]
                assert cand[:, 0].min() - 1e-6 <= xy[0] <= cand[:, 0].max() + 1e-6
                assert cand[:, 1].min() - 1e-6 <= xy[1] <= cand[:, 1].max() + 1e-6
    if g["type"] == "angle" and g["angle_vertex"] is not None:
        vs = g["angle_vertex"] if isinstance(g["angle_vertex"], list) else [g["angle_vertex"]]
        assert all(0 <= v < len(g["points"]) for v in vs)


def test_geometry_in_compute_all_matches_face_landmarks():
    L = rot2d(canonical_face(), -8.0)
    res = compute_all(IMG, make_face(K=6, blend=NEUTRAL, landmarks=L), None, None, None)
    with_geom = [r for r in res if r.value is not None]
    assert with_geom and all(r.geometry is not None for r in with_geom if r.id != "shape_typicality_distance")
    r = next(x for x in res if x.id == "intercanthal_index")
    ids = r.geometry["point_ids"]
    for lid, idx in (("en_r", 133), ("en_l", 362), ("ex_r", 33), ("ex_l", 263)):
        if lid in ids:
            np.testing.assert_allclose(r.geometry["points"][ids.index(lid)], L[idx, :2], atol=1e-6)
    assert {"en_r", "en_l"} <= set(ids)


def test_geometry_serialised_and_json_ready():
    import json
    from aesthetica.measure import result_to_dict
    res = compute_all(IMG, make_face(blend=NEUTRAL), None, None, None)
    d = [result_to_dict(r) for r in res]
    s = json.dumps(d, allow_nan=False)
    assert '"geometry"' in s
