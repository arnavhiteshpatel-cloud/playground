"""Registry schema tests (Team 3): measurements.yaml / landmark_map.yaml are complete and consistent."""
from __future__ import annotations

import copy

import pytest

from aesthetica.measure import load_landmark_map, load_registry, validate_registry
from aesthetica.measure.registry import REQUIRED_FIELDS, SENSITIVITY_KEYS
from aesthetica.types import REGIONS


def test_registry_valid_and_complete():
    doc = load_registry()
    assert validate_registry(doc) == []
    ms = doc["measurements"]
    assert len(ms) >= 80
    for m in ms:
        for f in REQUIRED_FIELDS:
            assert f in m, (m["id"], f)
        for k in SENSITIVITY_KEYS:
            assert m["sensitivity"][k]["level"] in ("low", "medium", "high")


def test_every_region_with_landmark_support_is_covered():
    regs = {m["region"] for m in load_registry()["measurements"]}
    for r in ("overall", "forehead", "hairline", "temples", "brows", "eyes", "periorbital", "midface", "cheekbones",
              "nose", "philtrum", "lips", "mouth", "chin", "jaw", "lower_face", "profile", "skin", "hair",
              "facial_hair", "ears", "neck", "smile"):
        assert r in regs, r
    assert regs <= set(REGIONS)


def test_norms_are_population_and_sex_specific_with_sources():
    for m in load_registry()["measurements"]:
        for n in m.get("reference_norms") or []:
            assert n["population"] and n["source_id"] and n["sex"] in ("male", "female", "pooled")


def test_community_ideals_are_separate_and_low_evidence():
    for m in load_registry()["measurements"]:
        c = m.get("community_claimed_ideal")
        if c:
            assert c["evidence_class"] in (4, 5)
        if m["role"] == "scored":
            assert m["aesthetic_association_evidence"]["class"] == 2


def test_validator_catches_errors():
    doc = copy.deepcopy(load_registry())
    bad = doc["measurements"][0]
    bad["compute"] = "no_such_function"
    bad["region"] = "elbow"
    del bad["sensitivity"]["yaw"]
    doc["measurements"].append(copy.deepcopy(doc["measurements"][1]))   # duplicate id
    errs = validate_registry(doc)
    joined = "\n".join(errs)
    assert "no_such_function" in joined and "elbow" in joined and "sensitivity.yaw" in joined and "duplicate" in joined


def test_landmark_map_fidelity_documented():
    lm = load_landmark_map()
    assert lm["tr"]["fidelity"] == "not_available"
    assert lm["go_r"]["fidelity"] in ("approximate", "poor")
    assert lm["zy_r"]["fidelity"] in ("approximate", "poor")
    for k, v in lm.items():
        assert v.get("notes") is not None and v.get("definition"), k
