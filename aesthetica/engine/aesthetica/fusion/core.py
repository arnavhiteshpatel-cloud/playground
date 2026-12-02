"""Statistical core of measurement-level fusion (no I/O, no engine types): robust, correlation-aware
inverse-variance weighting.

Model for one measurement observed by n inputs:  x_i = mu + b_i + e_i,
  e_i ~ N(0, v_i)   per-input uncertainty (the input's reported SD^2, inflated by its reliability class),
  b_i ~ N(0, tau^2) between-input heterogeneity not explained by v_i (random effects; estimated from the data),
  corr(e_i, e_j) = rho_ij  (frames of one video, or photos at the same pose/expression, share systematic error).

Estimator (``robust_fuse``):
  * weights  w_i = h_i / ((v_i + tau^2) * c_i), c_i = sum_j rho_ij (redundancy: k near-identical inputs share one
    input's weight), h_i = Huber weight of the standardised residual r_i = (x_i - mu) / sqrt(v_i + tau^2), k = 1.5;
  * tau^2: DerSimonian-Laird method of moments on the inputs' STATED variances (all inputs, no Huber
    down-weighting, effective df = n_eff - 1; ``heterogeneity``); mu = sum w_i x_i / sum w_i iterated with h_i
    (deterministic: weighted-median start);
  * Var(mu) = max(Var_RE, Var_FE * max(1, R_B^2)): Var_RE = w^T S w / (sum w)^2 with S_ij = rho_ij s_i s_j,
    s_i = sqrt(v_i + tau^2) (exact variance of the weighted mean under the correlation model - two copies of the
    same input never halve the interval); Var_FE the same without tau^2, inflated by the Birge ratio R_B^2 = Q/df
    when the inputs disagree beyond their stated SDs (validation v2: fused intervals under-covered without it);
  * the caller (fuse.py) additionally floors the fused SD at the systematic component of the best input
    (systematic errors such as perspective or pose drift do not average out across photos taken the same way);
  * n_eff = (sum w)^2 / (w^T rho w): the number of independent inputs worth of information.
Outliers (``leave_one_out``): z_i = (x_i - mu_-i) / sqrt(v_i + Var(mu_-i) + tau_-i^2) with the estimate refitted
without input i; |z| > 3 with >= 3 inputs => outlier (excluded one at a time, worst first, at most a third of inputs).
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np

HUBER_K = 1.5
OUTLIER_Z = 3.0


def weighted_median(x: np.ndarray, w: np.ndarray) -> float:
    o = np.argsort(x, kind="stable")
    cw = np.cumsum(w[o])
    return float(x[o][np.searchsorted(cw, 0.5 * cw[-1])])


def effective_n(rho: np.ndarray, w: Optional[np.ndarray] = None) -> float:
    rho = np.asarray(rho, float)
    w = np.ones(len(rho)) if w is None else np.asarray(w, float)
    den = float(w @ rho @ w)
    return float(w.sum() ** 2 / den) if den > 0 else 0.0


def correlated_mean(x, v, rho, w=None) -> tuple[float, float]:
    """Fixed-weight mean and its variance under correlation (weights default to 1/v)."""
    x, v, rho = np.asarray(x, float), np.asarray(v, float), np.asarray(rho, float)
    w = 1.0 / v if w is None else np.asarray(w, float)
    s = np.sqrt(v)
    mu = float(w @ x / w.sum())
    var = float(w @ (rho * np.outer(s, s)) @ w / w.sum() ** 2)
    return mu, var


def heterogeneity(x, vr, rho) -> dict:
    """Disagreement of the inputs beyond their STATED variances (all inputs, no Huber down-weighting, so that a
    disagreeing input cannot hide the heterogeneity): Cochran's Q with redundancy-corrected weights, effective
    df = n_eff - 1, DerSimonian-Laird tau^2 and the Birge ratio R_B^2 = Q / df."""
    x = np.asarray(x, float)
    vr = np.maximum(np.asarray(vr, float), 1e-18)
    c = np.asarray(rho, float).sum(1)
    b = 1.0 / (vr * c)
    mu = float(np.sum(b * x) / np.sum(b))
    Q = float(np.sum(b * (x - mu) ** 2))
    df = max(effective_n(rho) - 1.0, 0.0)        # independent-input count (equal weights): n - 1 if independent
    sw = float(np.sum(b))
    denom = sw - float(np.sum(b ** 2)) / sw
    tau2 = max(0.0, (Q - df) / denom) if (df > 0 and denom > 0) else 0.0
    birge2 = (Q / df) if df > 0 else 1.0
    I2 = max(0.0, (Q - df) / Q) if Q > 0 and df > 0 else 0.0
    return {"Q": Q, "df": df, "tau2": tau2, "birge2": birge2, "I2": I2}


def robust_fuse(x, v, rho=None, huber_k: float = HUBER_K, random_effects: bool = True, max_iter: int = 50,
                v_report=None, birge: bool = True) -> dict:
    """``v``: variances used for weighting (may be inflated by reliability); ``v_report``: the inputs' stated
    variances, used for heterogeneity and the reported Var(mu) (default ``v``), so a duplicated input keeps exactly
    its own SD. Heterogeneity is handled twice (the larger variance wins): random effects (tau^2 added to every
    input) and Birge-ratio inflation of the fixed-effect variance (x max(1, Q/df))."""
    x = np.asarray(x, float)
    v = np.maximum(np.asarray(v, float), 1e-18)
    vr = v if v_report is None else np.maximum(np.asarray(v_report, float), 1e-18)
    n = len(x)
    rho = np.eye(n) if rho is None else np.asarray(rho, float)
    c = rho.sum(1)
    if n == 1:
        return {"mu": float(x[0]), "var": float(vr[0]), "sd": float(math.sqrt(vr[0])), "weights": np.ones(1),
                "tau2": 0.0, "n_eff": 1.0, "Q": 0.0, "df": 0.0, "I2": 0.0, "birge2": 1.0, "var_re": float(vr[0]),
                "var_birge": float(vr[0]), "huber": np.ones(1), "redundancy": c, "iterations": 0,
                "residual_z": np.zeros(1)}
    het = heterogeneity(x, vr, rho)
    tau2 = het["tau2"] if random_effects else 0.0
    s2 = v + tau2
    b0 = 1.0 / (s2 * c)
    mu = weighted_median(x, b0)
    h = np.ones(n)
    it = 0
    for it in range(1, max_iter + 1):
        r = (x - mu) / np.sqrt(s2)
        h = np.where(np.abs(r) <= huber_k, 1.0, huber_k / np.maximum(np.abs(r), 1e-12))
        w = h / (s2 * c)
        mu_new = float(np.sum(w * x) / np.sum(w))
        done = abs(mu_new - mu) <= 1e-10 * (1 + abs(mu))
        mu = mu_new
        if done:
            break
    w = h / (s2 * c)
    sr = np.sqrt(vr + tau2)
    var_re = float(w @ (rho * np.outer(sr, sr)) @ w / w.sum() ** 2)
    s0 = np.sqrt(vr)
    var_fe = float(w @ (rho * np.outer(s0, s0)) @ w / w.sum() ** 2)
    var_b = var_fe * max(1.0, het["birge2"]) if birge else var_fe
    var = max(var_re, var_b)
    return {"mu": mu, "var": var, "sd": math.sqrt(max(var, 0.0)), "weights": w / w.sum(), "tau2": tau2,
            "n_eff": effective_n(rho, w), "Q": het["Q"], "df": het["df"], "I2": het["I2"], "birge2": het["birge2"],
            "var_re": var_re, "var_birge": var_b, "huber": h, "redundancy": c, "iterations": it,
            "residual_z": (x - mu) / sr}


def q_test_p(Q: float, df: float) -> Optional[float]:
    """Upper-tail chi-square p-value for the heterogeneity statistic (None when df <= 0)."""
    if df <= 0:
        return None
    from scipy.stats import chi2
    return float(chi2.sf(Q, df))


def leave_one_out(x, v, rho=None, v_report=None, **kw) -> np.ndarray:
    x = np.asarray(x, float)
    v = np.asarray(v, float)
    vr = v if v_report is None else np.asarray(v_report, float)
    n = len(x)
    rho = np.eye(n) if rho is None else np.asarray(rho, float)
    z = np.zeros(n)
    if n < 2:
        return z
    for i in range(n):
        k = np.arange(n) != i
        r = robust_fuse(x[k], v[k], rho[np.ix_(k, k)], v_report=vr[k], **kw)
        z[i] = (x[i] - r["mu"]) / math.sqrt(vr[i] + r["var"] + r["tau2"])
    return z


def fuse_with_outliers(x, v, rho=None, z_thr: float = OUTLIER_Z, max_frac: float = 1.0 / 3.0, v_report=None,
                       jackknife: bool = True, **kw) -> dict:
    """Iterative leave-one-out outlier rejection (worst first) followed by robust fusion of the kept inputs."""
    x = np.asarray(x, float)
    v = np.asarray(v, float)
    vr = v if v_report is None else np.asarray(v_report, float)
    n = len(x)
    rho = np.eye(n) if rho is None else np.asarray(rho, float)
    keep = np.ones(n, bool)
    z_all = np.zeros(n)
    outliers: list[int] = []
    max_out = int(math.floor(max_frac * n)) if n >= 3 else 0
    while keep.sum() >= 3 and len(outliers) < max_out:
        idx = np.where(keep)[0]
        z = leave_one_out(x[idx], v[idx], rho[np.ix_(idx, idx)], v_report=vr[idx], **kw)
        z_all[idx] = z
        j = int(np.argmax(np.abs(z)))
        if abs(z[j]) <= z_thr:
            break
        keep[idx[j]] = False
        outliers.append(int(idx[j]))
    idx = np.where(keep)[0]
    if len(idx) >= 2:
        z_all[idx] = leave_one_out(x[idx], v[idx], rho[np.ix_(idx, idx)], v_report=vr[idx], **kw)
    res = robust_fuse(x[idx], v[idx], rho[np.ix_(idx, idx)], v_report=vr[idx], **kw)
    # jackknife (leave-one-out) variance of the fused estimate: model-free between-input sensitivity
    var_jk = 0.0
    if len(idx) >= 2:
        mus = []
        for i in range(len(idx)):
            k = idx[np.arange(len(idx)) != i]
            mus.append(robust_fuse(x[k], v[k], rho[np.ix_(k, k)], v_report=vr[k], **kw)["mu"])
        mus = np.asarray(mus)
        m = len(mus)
        var_jk = float((m - 1) / m * np.sum((mus - mus.mean()) ** 2))
    res = dict(res)
    res["var_jackknife"] = var_jk
    if jackknife and var_jk > res["var"]:
        res["var"] = var_jk
        res["sd"] = math.sqrt(var_jk)
        res["jackknife_floor"] = True
    w = np.zeros(n)
    w[idx] = res["weights"]
    res.update({"weights_all": w, "keep": keep, "outliers": outliers, "z_loo": z_all})
    return res
