"""Tests for aesthetica.guidance (personalised retake / capture guidance). Synthetic inputs (no models needed)
except the final integration test, which is skipped when MediaPipe models are absent."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import pytest

from aesthetica import guidance
from aesthetica.guidance import core
from aesthetica.guidance._data import RESEARCH_PATH, build_table, measurement_specs, sensitivity_table
from aesthetica.paths import repo_root
from aesthetica.types import QualityIssue

KINDS = {"measured_adjustment", "target_setup"}


def make_input(iid="img0", yaw=0.0, pitch=0.0, roll=0.0, sd=(2.0, 2.0, 1.0), dist=None, exif_f35=None, issues=(),
               face=True, selected=True, metrics=None, rr=None, ipd=300.0):
    cam = None
    if dist is not None:
        est, lo, hi, lsd = dist
        cam = {"f35": exif_f35 or 30.0, "f35_source": "exif" if exif_f35 else "prior", "f_px": 3000.0,
               "distance_m": {"est": est, "lo": lo, "hi": hi, "log_sd": lsd, "method": "iris+exif" if exif_f35 else "fit"},
               "perspective_strength": {"nose_magnification_pct": 100 * 0.08 / est, "nose_magnification_lo": 100 * 0.08 / hi,
                                        "nose_magnification_hi": 100 * 0.08 / lo}}
    m = {"resolution": {"detection": "measured", "values": {"iod_px": ipd, "face_height_px": 800.0}}}
    m.update(metrics or {})
    return {"input_id": iid, "kind": "image", "width": 3000, "height": 4000, "face_detected": face,
            "n_faces": 1 if face else 0, "bbox": [1000, 1200, 2000, 2600] if face else None,
            "exif": {"focal_35mm": exif_f35, "lens_model": None},
            "pose": {"yaw": yaw, "pitch": pitch, "roll": roll, "sd": list(sd), "view_class": "frontal",
                     "view_yaw": yaw, "view_pitch": pitch} if face else None,
            "camera": cam, "expression": {"state": "neutral", "blendshapes_top": {}},
            "quality": {"issues": list(issues), "metrics": m, "overall_label": "good"},
            "region_reliability": rr or {}, "selected": selected, "used_for": ["measurements"] if selected else [],
            "detection": {"iod_px": ipd / 0.72}, "reasons": [], "error": None}


def make_measurements(iid="img0", not_measurable=()):
    out = []
    for mid, s in measurement_specs().items():
        nm = mid in not_measurable or s.get("view") == "profile"
        out.append({"id": mid, "name": s["name"], "region": s["region"], "role": s["role"],
                    "status": "not_measurable" if nm else "measured", "value": None if nm else 1.0,
                    "reliability": "unavailable" if nm else "moderate", "sd": None if nm else 0.01,
                    "reasons": (["region 'profile' unusable: view.no_profile (measured, -0.90): Frontal view"] if nm else []),
                    "per_input": [] if nm else [{"input_id": iid, "value": 1.0, "weight": 1.0}]})
    return out


def issue(id, type=None, severity="moderate", detection="measured", evidence=None, regions=None):
    return {"id": id, "type": type or id, "severity": severity, "detection": detection, "evidence": evidence or {},
            "affected_regions": regions or [], "affected_measurements": [], "impact": ""}


# ------------------------------------------------------------------------------------------------ contract
def test_contract_fields_and_order():
    inp = make_input(yaw=12.0, dist=(0.4, 0.36, 0.45, 0.06), exif_f35=26)
    items = guidance.generate([inp], make_measurements(), None)
    assert items, "guidance must not be empty"
    assert [i["priority"] for i in items] == list(range(1, len(items) + 1))
    for it in items:
        for k in ("priority", "title", "instruction", "rationale", "issue_ids", "kind", "expected_benefit",
                  "affected_measurements", "scope", "input_ids", "factor", "measured", "target", "quantified"):
            assert k in it, k
        assert it["kind"] in KINDS
        assert isinstance(it["expected_benefit"], str) and it["expected_benefit"]
    assert items[-1]["factor"] == "protocol" and "capture_plan" in items[-1]
    assert sum(i["show_in_retake"] for i in items) <= 3
    json.dumps(items)          # strict JSON-able


def test_quality_issue_dataclasses_accepted():
    qi = QualityIssue(id="occlusion.glasses", type="occlusion.glasses", severity="moderate", detection="reliable_detection",
                      evidence={}, affected_regions=["eyes"], affected_measurements=[])
    inp = make_input(issues=[qi], rr={"eyes": {"score": 0.7, "label": "moderate",
                                               "reasons": ["occlusion.glasses (reliable_detection, -0.30): Glasses"]}})
    items = guidance.generate([inp], make_measurements(), None)
    g = [i for i in items if i["factor"] == "glasses"]
    assert g and "occlusion.glasses" in g[0]["issue_ids"]
    assert g[0]["affected_measurements"], "glasses should affect eye measurements"


# ------------------------------------------------------------------------------------------------ quantification honesty
def test_yaw_direction_and_amount():
    items = guidance.generate([make_input(yaw=12.0, sd=(2.0, 2.0, 1.0))], make_measurements(), None)
    y = next(i for i in items if i["factor"] == "yaw")
    assert y["quantified"]
    assert "12°" in y["measured"] and "± 2°" in y["measured"] and "left" in y["measured"]   # yaw+ = own left
    assert "10°" in y["instruction"] and "right shoulder" in y["instruction"]
    # same yaw but large pose SD -> direction only
    items = guidance.generate([make_input(yaw=12.0, sd=(6.0, 2.0, 1.0))], make_measurements(), None)
    y = next(i for i in items if i["factor"] == "yaw")
    assert not y["quantified"] and not re.search(r"\d+°", y["instruction"].split("(")[0])


def test_small_yaw_within_sd_gives_no_item():
    items = guidance.generate([make_input(yaw=2.5, sd=(2.0, 2.0, 1.0))], make_measurements(), None)
    assert not [i for i in items if i["factor"] == "yaw"]


def test_pitch_direction():
    down = guidance.generate([make_input(pitch=18.0)], make_measurements(), None)
    p = next(i for i in down if i["factor"] == "pitch")
    assert "Lower the camera" in p["instruction"] and "looked down" in p["measured"]
    up = guidance.generate([make_input(pitch=-18.0)], make_measurements(), None)
    p = next(i for i in up if i["factor"] == "pitch")
    assert "Raise the camera" in p["instruction"] and "looked up" in p["measured"]


def test_distance_quantified_only_with_exif():
    q = guidance.generate([make_input(dist=(0.4, 0.36, 0.45, 0.06), exif_f35=26)], make_measurements(), None)
    d = next(i for i in q if i["factor"] == "distance")
    assert d["quantified"] and "40 cm" in d["measured"]
    nq = guidance.generate([make_input(dist=(0.4, 0.15, 1.1, 0.5))], make_measurements(), None)
    d = next(i for i in nq if i["factor"] == "distance")
    assert not d["quantified"]
    assert "no lens information" in d["measured"]
    assert not re.search(r"about \d+ cm from your face", d["measured"])
    assert any(i["factor"] == "intrinsics" for i in nq)


def test_dominant_error_first():
    """Close camera (0.3 m, EXIF) dominates a minor lighting issue -> distance ranks before lighting."""
    light = issue("light.harsh_side", severity="minor", evidence={"lr_asymmetry_stops": 0.7})
    rr = {r: {"score": 0.9, "label": "high", "reasons": ["light.harsh_side (measured, -0.10): light"]}
          for r in ("skin", "cheekbones", "jaw")}
    inp = make_input(dist=(0.3, 0.27, 0.33, 0.05), exif_f35=26, issues=[light], rr=rr,
                     metrics={"lighting": {"detection": "measured", "values": {"lr_asymmetry_stops": 0.7}}})
    ex = guidance.explain([inp], make_measurements(), None)
    order = [i["factor"] for i in ex["items"]]
    assert order.index("distance") < order.index("light_harsh")
    assert ex["dominant_factor"] == "distance"
    # far camera: no distance item at all
    far = guidance.explain([make_input(dist=(2.0, 1.8, 2.2, 0.05), exif_f35=77)], make_measurements(), None)
    assert "distance" not in [i["factor"] for i in far["items"]]


def test_no_face_is_blocking():
    items = guidance.generate([make_input(face=False)], [], None)
    assert items[0]["factor"] == "no_face" and items[0]["blocking"] and items[0]["priority_class"] == "P0"


def test_profile_view_suggested_for_frontal_only():
    items = guidance.generate([make_input()], make_measurements(), None)
    v = [i for i in items if i["factor"] == "view_profile"]
    assert v and v[0]["kind"] == "target_setup" and v[0]["scope"] == "analysis"
    assert all(measurement_specs()[m]["view"] == "profile" for m in v[0]["affected_measurements"])


def test_oblique_input_with_frontal_is_a_view_not_an_error():
    a = make_input("img0", yaw=0.0)
    b = make_input("img1", yaw=44.0, selected=False)     # within 45 +/- 5 -> accepted view
    items = guidance.generate([a, b], make_measurements(), None)
    assert not [i for i in items if i["factor"] == "yaw"]
    c = make_input("img1", yaw=30.0, selected=False)     # 15 deg short of the 45 target
    items = guidance.generate([a, c], make_measurements(), None)
    y = [i for i in items if i["factor"] == "yaw"]
    assert y and "three-quarter" in y[0]["title"]


def test_same_issue_in_two_photos_grouped():
    a = make_input("img0", yaw=12.0)
    b = make_input("img1", yaw=14.0, selected=False)
    items = guidance.generate([a, b], make_measurements(), None)
    y = [i for i in items if i["factor"] == "yaw"]
    assert len(y) == 1 and set(y[0]["input_ids"]) == {"img0", "img1"} and y[0]["scope"] == "analysis"


def test_mirror_caveat_without_exif():
    items = guidance.generate([make_input(yaw=12.0)], make_measurements(), None)
    y = next(i for i in items if i["factor"] == "yaw")
    assert "mirror" in y["instruction"]
    items = guidance.generate([make_input(yaw=12.0, exif_f35=26)], make_measurements(), None)
    y = next(i for i in items if i["factor"] == "yaw")
    assert "mirror" not in y["instruction"]


def test_capture_plan_consistent_with_spec():
    ex = guidance.explain([make_input(yaw=12.0, dist=(0.4, 0.36, 0.45, 0.06), exif_f35=26)], make_measurements(), None)
    plan = ex["capture_plan"]
    g = plan["gates"]
    assert g["distance_m"]["ok_min"] == 1.2 and g["distance_m"]["block_below"] == 0.7 and g["distance_m"]["ok_max"] == 2.5
    assert g["ipd_px"] == {**g["ipd_px"], "preferred_min": 180, "hard_min": 90}
    assert g["roll_deg"]["max"] == 3 and g["field_angle_deg"]["max"] == 10
    views = {v["id"]: v for v in plan["views"]}
    assert views["frontal"]["yaw_tol_deg"] == 2 and views["profile_left"]["target_yaw_deg"] == 90
    assert views["frontal"]["status"] in ("retake", "have")
    assert plan["personalised_emphasis"] and plan["personalised_emphasis"][0]["factor"] in ("yaw", "distance")
    assert any("1.5-2 m" in c for c in plan["pre_capture_checklist"])


def test_engine_limitations_never_blamed_on_photo():
    meas = make_measurements()
    for m in meas:
        if m["id"] == "skin_texture_index":
            m.update(status="not_measurable", reasons=["raw2d: upstream metric 'skin.texture_index' not provided by quality/segmentation"])
    ex = guidance.explain([make_input(yaw=12.0)], meas, None)
    assert all("skin_texture_index" not in i["affected_measurements"] for i in ex["items"])


def test_empty_measurements_still_rank():
    items = guidance.generate([make_input(yaw=15.0)], [], None)
    assert any(i["factor"] == "yaw" for i in items)


# ------------------------------------------------------------------------------------------------ data files
def test_sensitivity_table_loaded():
    t = sensitivity_table()
    assert "nose_to_face_width_ratio" in t and t["nose_to_face_width_ratio"]["distance"]
    assert core.interp([[0, 0], [10, 1]], 5) == pytest.approx(0.5)


def test_shipped_table_matches_research_file():
    src = repo_root() / RESEARCH_PATH
    if not src.exists():
        pytest.skip("research sensitivity file not present")
    fresh = build_table(src)["measurements"]
    shipped = sensitivity_table()
    assert set(fresh) == set(shipped)
    for mid in ("facial_index", "nose_to_face_width_ratio"):
        assert fresh[mid]["between_sd"] == pytest.approx(shipped[mid]["between_sd"])
        assert fresh[mid]["distance"] == shipped[mid]["distance"]


# ------------------------------------------------------------------------------------------------ integration
def _models_present():
    try:
        from aesthetica.detect.landmarker import _resolve_model
        return Path(_resolve_model()).exists()
    except Exception:  # noqa: BLE001
        return False


@pytest.mark.skipif(not _models_present(), reason="MediaPipe models not installed")
def test_pipeline_produces_guidance_and_recommendations(tmp_path):
    from aesthetica.pipeline import analyze
    img = repo_root() / "data" / "dev_faces" / "tpdne_8.jpg"
    if not img.exists():
        pytest.skip("dev face missing")
    res = analyze([str(img)], {"write_artifacts": False, "tta": 2, "reconstruct": False,
                               "user_prefs": {"photo_purpose": "analysis_capture", "budget": "low"}})
    assert res["guidance"], res["limitations"]
    assert res["guidance"][-1]["factor"] == "protocol"
    assert not any("guidance" in lim and "fail" in lim for lim in res["limitations"])
    assert not any("recommend" in lim and "fail" in lim for lim in res["limitations"])
    assert isinstance(res["recommendations"], list)
    for r in res["recommendations"]:
        assert r["priority_tier"] in ("high", "optional", "low_confidence")


# ------------------------------------------------------------------------------------------------ validation v2 regression
@pytest.mark.parametrize("case", ["yaw30", "side_light", "camera_low", "too_close"])
def test_measured_fix_precedes_generic_view_requests(case):
    """validation/results/engine_validation_v2.md §5: in 12/25 retake loops a generic 'add a view' item outranked the
    measured fix (yaw30 -> view_frontal, side_light -> view_profile). Measured, input-specific corrections must come
    first unless the input is unusable."""
    meas = make_measurements()
    if case == "yaw30":
        inp = make_input(yaw=30.0, exif_f35=50, dist=(0.8, 0.72, 0.88, 0.05))
        want = "yaw"
    elif case == "side_light":
        light = issue("light.harsh_side", severity="moderate", evidence={"lr_asymmetry_stops": 1.6})
        rr = {r: {"score": 0.7, "label": "moderate", "reasons": ["light.harsh_side (measured, -0.30): light"]}
              for r in ("skin", "cheekbones", "jaw", "profile")}
        inp = make_input(exif_f35=50, dist=(1.6, 1.45, 1.75, 0.05), issues=[light], rr=rr,
                         metrics={"lighting": {"detection": "measured", "values": {"lr_asymmetry_stops": 1.6}}})
        want = "light_harsh"
    elif case == "camera_low":
        inp = make_input(pitch=-20.0, exif_f35=50, dist=(1.6, 1.45, 1.75, 0.05))
        want = "pitch"
    else:
        inp = make_input(exif_f35=52, dist=(0.28, 0.25, 0.31, 0.05))
        want = "distance"
    items = guidance.generate([inp], meas, None)
    first = items[0]
    assert first["factor"] == want and first["kind"] == "measured_adjustment", [i["factor"] for i in items[:4]]
    views = [i["priority"] for i in items if i["factor"] in ("view_frontal", "view_profile", "view_oblique", "video")]
    fixes = [i["priority"] for i in items if i["kind"] == "measured_adjustment" and not i["informational"]]
    assert not views or max(fixes) < min(views)
    assert first["show_in_retake"]


def test_unusable_input_still_first():
    items = guidance.generate([make_input("img0", face=False), make_input("img1", yaw=12.0)], make_measurements("img1"), None)
    assert items[0]["factor"] == "no_face" and items[0]["blocking"]
