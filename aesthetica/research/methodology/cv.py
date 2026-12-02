"""Cross-validation machinery and candidate models (Team 9).  Subject-grouped folds (one row per face for the
neutral-front evaluation; any augmentation rows of the same person always stay in the same fold)."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.decomposition import PCA
from sklearn.linear_model import Ridge

import features as F
from features import S

RNG_SEED = 7

# ------------------------------------------------------------------ community ideal table (candidate a)
# Ranges as recorded in registry/measurements.yaml `community_claimed_ideal` / registry/community_measurements.yaml
# converted to the registry's definitions where the direction differs.  (lo, hi) per sex; None = no claim.
COMMUNITY_IDEALS = {
    "canthal_tilt_deg": {"male": (5.0, 7.0), "female": (5.0, 10.0)},
    "eye_separation_ratio": {"male": (0.45, 0.47), "female": (0.45, 0.48)},
    "fwhr": {"male": (1.9, 2.05), "female": (1.85, 9.9)},
    "midface_ratio": {"male": (0.95, 1.0), "female": (1.0, 1.05)},
    "chin_philtrum_ratio": {"male": (2.0, 2.75), "female": (2.0, 2.5)},
    "bigonial_bizygomatic_ratio": {"male": (0.88, 1.0), "female": (0.85, 0.97)},
    "nose_to_mouth_width_ratio": {"male": (1 / 1.618, 1 / 1.42), "female": (1 / 1.67, 1 / 1.5)},
    "lip_height_ratio": {"male": (0.5, 1 / 1.5), "female": (0.5, 0.625)},
    "eye_aspect_ratio": {"male": (1 / 3.7, 1 / 3.0), "female": None},
}


def community_score(df: pd.DataFrame, ref: pd.DataFrame) -> np.ndarray:
    """Additive community-ideal score: per metric 0 inside the claimed range, else -(distance to the range) / SD
    (SD = between-face SD in the reference rows), plus -max(0, z_asymmetry); equal-weight mean of available terms."""
    out = np.zeros(len(df))
    cnt = np.zeros(len(df))
    for mid, rng in COMMUNITY_IDEALS.items():
        col = f"m:{mid}"
        if col not in df:
            continue
        sd = ref[col].std()
        for i, (v, sex) in enumerate(zip(df[col].to_numpy(), df["sex"].to_numpy())):
            r = rng.get(sex) if rng else None
            if r is None or not np.isfinite(v):
                continue
            d = (r[0] - v) if v < r[0] else (v - r[1]) if v > r[1] else 0.0
            out[i] += -d / sd
            cnt[i] += 1
    col = "m:facial_asymmetry_index"
    if col in df:
        mu, sd = ref[col].mean(), ref[col].std()
        v = df[col].to_numpy()
        ok = np.isfinite(v)
        out[ok] += -np.maximum(0, (v[ok] - mu) / sd)
        cnt[ok] += 1
    return np.where(cnt > 0, out / np.maximum(cnt, 1), 0.0)


# ------------------------------------------------------------------ fold-specific shape features
class ShapeModel:
    """Sex-specific reference means (GPA), male-female axis and face-space PCA, fitted on training rows."""

    def __init__(self, mode: str = "2d", n_pc: int = 10):
        self.mode, self.n_pc = mode, n_pc

    def _xy(self, lm):
        return S.frontal_xy(lm, self.ref3d, self.mode)

    def fit(self, df: pd.DataFrame):
        self.ref3d = None
        if self.mode == "3d":
            self.ref3d = S.gpa_batch(np.stack([S.config(l, "3d") for l in df["_lm"]]))
        xy = np.stack([self._xy(l) for l in df["_lm"]])
        self.mean_all = S.gpa_batch(xy)
        self.means = {}
        sex = df["sex"].to_numpy()
        for s in ("female", "male"):
            idx = np.where(sex == s)[0]
            self.means[s] = S.gpa_batch(xy[idx]) if len(idx) else self.mean_all
        al, _ = S.align_batch(xy, self.mean_all)
        V = (al - S._center_scale(self.mean_all)).reshape(len(xy), -1)
        axis = V[sex == "male"].mean(0) - V[sex == "female"].mean(0)
        self.axis = axis / np.linalg.norm(axis)
        self.pca = PCA(n_components=min(self.n_pc, len(df) - 1), random_state=0).fit(V)
        return self

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        xy = np.stack([self._xy(l) for l in df["_lm"]])
        sex = df["sex"].to_numpy()
        typ = np.zeros(len(df))
        for s in ("female", "male"):
            m = sex == s
            if m.any():
                typ[m] = 100.0 * S.align_batch(xy[m], self.means[s])[1]
        al, _ = S.align_batch(xy, self.mean_all)
        V = (al - S._center_scale(self.mean_all)).reshape(len(xy), -1)
        pcs = self.pca.transform(V)
        out = pd.DataFrame({"typ": typ, "dimorph": V @ self.axis}, index=df.index)
        for k in range(pcs.shape[1]):
            out[f"pc{k+1}"] = pcs[:, k]
        out["typ_maha"] = np.sqrt(np.sum(pcs ** 2 / self.pca.explained_variance_, axis=1))
        return out


# ------------------------------------------------------------------ helpers
def zfit(train: pd.DataFrame, cols, by_sex=True):
    st = {}
    for c in cols:
        if by_sex:
            for s in ("female", "male"):
                v = train.loc[train.sex == s, c]
                st[(c, s)] = (v.mean(), v.std() if v.std() > 0 else 1.0)
        else:
            st[(c, None)] = (train[c].mean(), train[c].std())
    return st


def zapply(df: pd.DataFrame, cols, st, by_sex=True) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    for c in cols:
        if by_sex:
            mu = df["sex"].map(lambda s: st[(c, s)][0])
            sd = df["sex"].map(lambda s: st[(c, s)][1])
        else:
            mu, sd = st[(c, None)]
        out[c] = (df[c] - mu) / sd
    return out


def impute_zero(X: pd.DataFrame) -> pd.DataFrame:
    """Missing component -> 0 (= reference mean after z-scoring): never treated as unfavourable."""
    return X.fillna(0.0)


def ridge_cv_alpha(X, y, groups, alphas=(0.1, 1, 3, 10, 30, 100, 300, 1000), k=5, seed=0):
    if len(np.unique(groups)) == len(groups):
        # one row per subject: exact leave-one-out (= leave-one-subject-out) via efficient GCV/SVD
        from sklearn.linear_model import RidgeCV
        return float(RidgeCV(alphas=alphas, gcv_mode="svd").fit(X, y).alpha_)
    rng = np.random.default_rng(seed)
    ug = np.unique(groups)
    perm = rng.permutation(ug)
    fold_of = {g: i % k for i, g in enumerate(perm)}
    f = np.array([fold_of[g] for g in groups])
    best, best_err = alphas[0], np.inf
    for a in alphas:
        err = 0.0
        for i in range(k):
            tr, te = f != i, f == i
            m = Ridge(alpha=a).fit(X[tr], y[tr])
            err += np.sum((m.predict(X[te]) - y[te]) ** 2)
        if err < best_err:
            best, best_err = a, err
    return best


def grouped_folds(groups, k, seed, strata=None):
    """Assign each group to a fold; stratified round-robin by strata (e.g. dataset x sex)."""
    rng = np.random.default_rng(seed)
    gdf = pd.DataFrame({"g": groups, "s": strata if strata is not None else 0}).drop_duplicates("g")
    fold_of = {}
    for _, sub in gdf.groupby("s"):
        gs = rng.permutation(sub["g"].to_numpy())
        off = rng.integers(0, k)
        for i, g in enumerate(gs):
            fold_of[g] = (i + off) % k
    return np.array([fold_of[g] for g in groups])


# ------------------------------------------------------------------ metrics
def metrics(y, p, resid_sd=None, level=0.80, B=2000, seed=0):
    y, p = np.asarray(y, float), np.asarray(p, float)
    ok = np.isfinite(y) & np.isfinite(p)
    y, p = y[ok], p[ok]
    rng = np.random.default_rng(seed)
    n = len(y)
    r = stats.pearsonr(y, p)[0]
    rho = stats.spearmanr(y, p)[0]
    mae = np.mean(np.abs(y - p))
    boots = []
    for _ in range(B):
        i = rng.integers(0, n, n)
        if np.std(p[i]) == 0:
            continue
        boots.append((np.corrcoef(y[i], p[i])[0, 1], np.mean(np.abs(y[i] - p[i]))))
    boots = np.array(boots)
    slope = np.polyfit(p, y, 1)[0] if np.std(p) > 0 else np.nan
    out = {"n": int(n), "r": float(r), "r_ci": [float(np.percentile(boots[:, 0], 2.5)), float(np.percentile(boots[:, 0], 97.5))],
           "spearman": float(rho), "mae": float(mae),
           "mae_ci": [float(np.percentile(boots[:, 1], 2.5)), float(np.percentile(boots[:, 1], 97.5))],
           "calib_slope": float(slope), "mean_bias": float(np.mean(p - y))}
    if resid_sd is not None:
        zq = stats.norm.ppf(0.5 + level / 2)
        sd = np.asarray(resid_sd, float)[ok] if np.ndim(resid_sd) else resid_sd
        out["coverage80"] = float(np.mean(np.abs(y - p) <= zq * sd))
        out["interval80_halfwidth"] = float(np.mean(zq * sd))
    return out
