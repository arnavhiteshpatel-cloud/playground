"""Integrate the science team's grading into registry/measurements.yaml (idempotent).

1. Always: link every measurement to the Team 2 feature family (research/science/feature_priors.yaml) and its evidence
   ids/classes (research/science/evidence.yaml) under aesthetic_association_evidence.science_team.
2. If research/reviews/proposed_measurement_evidence_grades.yaml exists (independent reviewer): apply the proposed
   class/note/sources to every evidence field that is still 'to_be_reviewed'; keep the previous value in
   aesthetic_association_evidence.provenance. Proposals that would change an already-graded field are NOT applied but
   recorded as reviewer_proposal + grade_conflict for the coordinator.
Run: .venv/bin/python research/anatomy/tools/apply_evidence_grades.py
"""
from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
REG = ROOT / "registry" / "measurements.yaml"
EVID = ROOT / "research" / "science" / "evidence.yaml"
PRIORS = ROOT / "research" / "science" / "feature_priors.yaml"
REVIEW = ROOT / "research" / "reviews" / "proposed_measurement_evidence_grades.yaml"

SYMMETRY = {"facial_asymmetry_index", "eyes_region_asymmetry", "brows_region_asymmetry", "nose_region_asymmetry",
            "mouth_region_asymmetry", "jaw_region_asymmetry", "cheeks_region_asymmetry", "eye_height_difference",
            "brow_height_difference", "mouth_corner_height_difference", "nasal_tip_deviation", "chin_deviation",
            "hemiface_width_asymmetry", "nasal_deviation_deg"}
OVERRIDE = {
    "shape_typicality_distance": ["averageness"], "shape_dimorphism_index": ["dimorphism"],
    "fwhr": ["fwhr", "adiposity"], "facial_index": ["adiposity", "thirds_proportions"], "face_width_mm": ["adiposity"],
    "bigonial_bizygomatic_ratio": ["adiposity", "chin_jaw"], "midface_ratio": ["thirds_proportions", "eye_region_metrics"],
    "eme_angle_deg": ["thirds_proportions", "eye_region_metrics"], "forehead_height_mm": ["hair_facial_hair"],
    "hair_forehead_coverage": ["hair_facial_hair"], "facial_hair_coverage": ["hair_facial_hair"],
    "skin_texture_index": ["skin_texture"], "skin_tone_evenness": ["skin_homogeneity"],
    "periorbital_darkness": ["skin_homogeneity", "youthfulness_cues"], "brow_to_lid_distance_ratio": ["eye_region_metrics", "eyebrows"],
    "smile_gingival_display": ["dental_smile"], "smile_buccal_corridor_ratio": ["dental_smile"], "smile_width_ratio": ["dental_smile", "expression"],
    "nasofrontal_angle_deg": ["nose", "profile"], "nasolabial_angle_deg": ["nose", "profile"], "nasal_tip_projection_ratio": ["nose", "profile"],
    "mentolabial_angle_deg": ["chin_jaw", "profile"], "gonial_angle_softtissue_deg": ["chin_jaw"],
    "face_width_level": ["thirds_proportions"], "forehead_width_ratio": ["thirds_proportions"],
    "bitemporal_bizygomatic_ratio": ["thirds_proportions"], "philtrum_to_upper_vermilion_ratio": ["lips", "thirds_proportions"],
    "chin_philtrum_ratio": ["thirds_proportions", "chin_jaw"],
}
BY_REGION = {"eyes": ["eye_region_metrics"], "periorbital": ["eye_region_metrics"], "brows": ["eyebrows"], "nose": ["nose"],
             "lips": ["lips"], "mouth": ["lips"], "philtrum": ["lips"], "chin": ["chin_jaw"], "jaw": ["chin_jaw"],
             "profile": ["profile"], "overall": ["thirds_proportions"], "lower_face": ["thirds_proportions"],
             "midface": ["thirds_proportions"], "forehead": ["thirds_proportions"], "temples": ["thirds_proportions"],
             "cheekbones": ["adiposity"], "skin": ["skin_texture"], "hair": ["hair_facial_hair"], "facial_hair": ["hair_facial_hair"],
             "smile": ["dental_smile"], "hairline": ["hair_facial_hair"], "ears": [], "neck": []}


def families_for(m):
    if m["id"] in OVERRIDE:
        return OVERRIDE[m["id"]]
    if m["id"] in SYMMETRY:
        return ["symmetry"]
    return BY_REGION.get(m["region"], [])


def parse_review(doc):
    """Flexible reader: list or {measurements|grades|proposals|items: [...]} or {id: {...}}."""
    if doc is None:
        return {}
    items = doc
    if isinstance(doc, dict):
        for k in ("measurements", "grades", "proposals", "items", "proposed_grades"):
            if k in doc:
                items = doc[k]
                break
    out = {}
    if isinstance(items, dict):
        items = [dict(v, id=k) if isinstance(v, dict) else {"id": k, "class": v} for k, v in items.items()]
    for it in items or []:
        if not isinstance(it, dict):
            continue
        mid = it.get("id") or it.get("measurement_id") or it.get("measurement")
        cls = None
        for k in ("proposed_class", "evidence_class", "class", "grade", "proposed_grade"):
            if k in it:
                cls = it[k]
                break
        if isinstance(cls, str) and cls.strip()[:2].strip("()").isdigit():
            cls = int(cls.strip().strip("(")[0])
        if mid is None or cls is None:
            continue
        out[mid] = {"class": cls, "note": it.get("association_summary") or it.get("note") or it.get("rationale") or it.get("justification") or "",
                    "extra": {k: it[k] for k in ("confidence", "science_coverage", "role_recommendation") if k in it},
                    "source_ids": list(it.get("source_ids") or it.get("sources") or it.get("evidence_ids") or []),
                    "raw": it}
    return out


def main():
    ev = {f["id"]: f for f in yaml.safe_load(open(EVID))["findings"]}
    pri = yaml.safe_load(open(PRIORS))["families"]
    doc = yaml.safe_load(open(REG))
    review = parse_review(yaml.safe_load(open(REVIEW))) if REVIEW.exists() else {}
    applied, conflicts, missing = [], [], []
    for m in doc["measurements"]:
        a = m["aesthetic_association_evidence"]
        fams = [f for f in families_for(m) if f in pri]
        if fams:
            ids = list(dict.fromkeys(i for f in fams for i in (pri[f].get("evidence_ids") or [])))
            a["science_team"] = OrderedDict([
                ("families", fams),
                ("recommendation", {f: pri[f].get("recommendation") for f in fams}),
                ("relative_importance", {f: pri[f].get("relative_importance") for f in fams}),
                ("findings", [OrderedDict([("id", i), ("class", ev[i]["evidence_class"]), ("status", ev[i].get("status")),
                                           ("claim", ev[i]["claim"])]) for i in ids if i in ev]),
                ("source", "research/science/feature_priors.yaml + evidence.yaml (Team 2)")])
        if not review:
            continue
        p = review.get(m["id"])
        if p is None:
            if a.get("class") == "to_be_reviewed":
                missing.append(m["id"])
            continue
        reviewed = str(a.get("graded_by") or "").startswith("independent reviewer")
        if reviewed and p["class"] == a.get("class"):
            # refresh the reviewer's text/metadata (earlier tool version kept the pre-review note)
            a["note"] = p["note"] or a.get("note")
            a["source_ids"] = list(dict.fromkeys(list(p["source_ids"]) + [str(REVIEW.relative_to(ROOT))]))
            a.update(p["extra"])
            applied.append(m["id"])
            continue
        if a.get("class") == "to_be_reviewed":
            prov = list(a.get("provenance") or [])
            prov.append({"class": a.get("class"), "note": a.get("note"), "source_ids": a.get("source_ids"), "set_by": "Team 3 (initial registry)"})
            a["provenance"] = prov
            a["class"] = p["class"]
            a["note"] = p["note"] or a.get("note")
            a["source_ids"] = list(dict.fromkeys(list(p["source_ids"]) + [str(REVIEW.relative_to(ROOT))]))
            a["graded_by"] = "independent reviewer (research/reviews/proposed_measurement_evidence_grades.yaml)"
            a.update(p["extra"])
            applied.append(m["id"])
        elif p["class"] != a.get("class"):
            a["reviewer_proposal"] = {"class": p["class"], "note": p["note"], "source_ids": p["source_ids"]}
            a["grade_conflict"] = True
            conflicts.append(m["id"])

    class D(yaml.SafeDumper):
        def ignore_aliases(self, data):
            return True
    D.add_representer(OrderedDict, lambda dumper, data: dumper.represent_dict(data.items()))
    REG.write_text(yaml.dump(doc, Dumper=D, sort_keys=False, allow_unicode=True, width=140, default_flow_style=False))
    print(f"review file: {'present' if REVIEW.exists() else 'ABSENT'}; applied {len(applied)}, conflicts {conflicts}, "
          f"still to_be_reviewed without proposal {missing}")


if __name__ == "__main__":
    main()
