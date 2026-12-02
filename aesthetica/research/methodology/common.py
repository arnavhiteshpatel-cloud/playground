"""Shared loaders for the methodology experiments (Team 9). Rater-level data stay in data/ (git-ignored);
only aggregate statistics are written to research/methodology/results/."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
DERIVED = DATA / "derived"
FEAT = DERIVED / "features"
RESULTS = ROOT / "research" / "methodology" / "results"
RESULTS.mkdir(parents=True, exist_ok=True)
STRICT_EXCLUDE_LONDON = {"031", "135"}   # no recorded age -> adult status unverifiable (strict mode)


def london_info() -> pd.DataFrame:
    i = pd.read_csv(DATA / "face_research_lab_london" / "london_faces_info.csv", dtype={"face_id": str})
    i["face_id"] = i["face_id"].str.zfill(3)
    return i


def london_ratings(strict: bool = True, adult_raters: bool = True):
    """Returns (matrix raters x faces as float array, face_ids, rater_meta DataFrame).  Raters aged < 18 (189
    raters aged 17) are excluded by default (review_wave1 F-02)."""
    r = pd.read_csv(DATA / "face_research_lab_london" / "london_faces_ratings.csv")
    if adult_raters:
        r = r[r["rater_age"] >= 18].reset_index(drop=True)
    cols = [c for c in r.columns if c.startswith("X")]
    ids = [c[1:].zfill(3) for c in cols]
    keep = [k for k, f in enumerate(ids) if not (strict and f in STRICT_EXCLUDE_LONDON)]
    M = r[cols].to_numpy(dtype=float)[:, keep]
    return M, [ids[k] for k in keep], r[["rater_sex", "rater_sexpref", "rater_age"]].copy()


def tdsk_ratings(face_sex: str):
    """face_sex: 'female' | 'male'.  Returns (raters x faces, face_ids, rater_meta)."""
    f = {"female": "3dsk_women_att.csv", "male": "3dsk_men_att.csv"}[face_sex]
    d = pd.read_csv(DATA / "3dsk_face_set" / f)
    cols = list(d.columns[3:])
    return d[cols].to_numpy(dtype=float), cols, d[["sex", "sexpref", "age"]].copy()


def tdsk_info() -> pd.DataFrame:
    txt = (DATA / "3dsk_face_set" / "age_data.csv").read_text().replace("\r", "\n")
    from io import StringIO
    return pd.read_csv(StringIO(txt))


def face_table(strict: bool = True) -> pd.DataFrame:
    """One row per rated face: dataset, face_id, sex, age, eth (London only, audit only), panel mean / sd / n,
    within-(dataset, sex) z of the panel mean (the modelling target), and the rater-leniency-adjusted mean."""
    rows = []
    M, ids, _ = london_ratings(strict)
    info = london_info().set_index("face_id")
    for sex in ("female", "male"):
        cols = [k for k, f in enumerate(ids) if info.loc[f, "face_gender"] == sex]
        sub = M[:, cols]
        for j, k in enumerate(cols):
            v = sub[:, j]
            v = v[np.isfinite(v)]
            f = ids[k]
            rows.append(dict(dataset="london", face_id=f, sex=sex, age=info.loc[f, "face_age"],
                             eth=info.loc[f, "face_eth"], mean=v.mean(), sd=v.std(ddof=1), n=len(v)))
    ti = tdsk_info().set_index("face")
    for sex in ("female", "male"):
        M2, ids2, _ = tdsk_ratings(sex)
        for j, f in enumerate(ids2):
            v = M2[:, j]
            rows.append(dict(dataset="3dsk", face_id=f, sex=sex, age=ti.loc[f, "age"] if f in ti.index else np.nan,
                             eth=None, mean=v.mean(), sd=v.std(ddof=1), n=len(v)))
    df = pd.DataFrame(rows)
    df["z"] = df.groupby(["dataset", "sex"])["mean"].transform(lambda x: (x - x.mean()) / x.std(ddof=1))
    df["uid"] = df["dataset"] + ":" + df["face_id"]
    return df


def load_feature(key: str):
    j = FEAT / f"{key}.json"
    n = FEAT / f"{key}.npz"
    if not (j.exists() and n.exists()):
        return None, None
    return json.loads(j.read_text()), dict(np.load(n, allow_pickle=False))


def feature_key(dataset: str, face_id: str, pose: str = "nf") -> str:
    if dataset == "3dsk":
        return f"3dsk__{face_id}"
    return f"london_{pose}__{face_id}"


def save_json(name: str, obj) -> Path:
    p = RESULTS / name
    p.write_text(json.dumps(obj, indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)))
    return p
