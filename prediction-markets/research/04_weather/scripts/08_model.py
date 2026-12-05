"""Walk-forward predictive distribution for the CLI daily max (and min) per city.

For each (city, kind in {high,low}, decision in {eve, morn}) and each target month M:
  * training data = all days with date < first day of M (minus 1 day for truth availability),
    trailing 730 days.
  * mean model: OLS  y = a + sum_m b_m * f_m   using the models available that day
    (NBM missing before Oct-2024 and sporadically -> fallback fit without NBM).
  * residual distribution: empirical residuals of the training fit within +-60 day-of-year of
    the target day (seasonal spread), smoothed with a Gaussian kernel (bw 0.6F).
  * P(CLI = k) = P(k-0.5 <= mu + eps < k+0.5) (CLI is whole-degree F).
Outputs data/raw/04_weather/pred_<kind>_<dec>.parquet with mu, sigma-proxy and an integer
probability vector stored as cdf evaluator params (residual sample is re-derived at backtest).
To keep it simple we store P(CLI <= k) for k in [lo..hi] as a JSON list.
"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import pandas as pd, numpy as np
from scipy.stats import norm

D = ROOT / "data/raw/04_weather"
F = pd.read_parquet(D / "features.parquet")
F["date"] = pd.to_datetime(F.date)
BW = 0.6


def cols(kind, dec):
    agg = "max" if kind == "high" else "min"
    if dec == "morn" and kind == "low":
        return None
    return [f"{m}_{dec}_{agg}" for m in ("gfs", "ecm", "nbm")]


def fit(X, y):
    A = np.c_[np.ones(len(X)), X]
    beta, *_ = np.linalg.lstsq(A, y, rcond=None)
    return beta


def run(kind, dec, start="2025-01-01", end="2026-12-31"):
    c = cols(kind, dec)
    if c is None: return None
    ycol = kind
    out = []
    for city, G in F.groupby("city"):
        G = G.sort_values("date").reset_index(drop=True)
        for M in pd.date_range(start, end, freq="MS"):
            tr = G[(G.date < M - pd.Timedelta(days=1)) & (G.date >= M - pd.Timedelta(days=730))].dropna(subset=[ycol, c[0], c[1]])
            te = G[(G.date >= M) & (G.date < M + pd.offsets.MonthBegin(1))].dropna(subset=[c[0], c[1]])
            if len(tr) < 150 or len(te) == 0: continue
            # full model (with nbm) and fallback
            trn = tr.dropna(subset=[c[2]])
            b_full = fit(trn[c].values, trn[ycol].values) if len(trn) >= 150 else None
            b_fb = fit(tr[c[:2]].values, tr[ycol].values)
            res_fb = tr[ycol].values - (b_fb[0] + tr[c[:2]].values @ b_fb[1:])
            res_full = (trn[ycol].values - (b_full[0] + trn[c].values @ b_full[1:])) if b_full is not None else None
            doy_tr = tr.date.dt.dayofyear.values; doy_trn = trn.date.dt.dayofyear.values
            for _, r in te.iterrows():
                use_full = b_full is not None and not np.isnan(r[c[2]])
                if use_full:
                    mu = b_full[0] + r[c].values.astype(float) @ b_full[1:]; res = res_full; doy = doy_trn
                else:
                    mu = b_fb[0] + r[c[:2]].values.astype(float) @ b_fb[1:]; res = res_fb; doy = doy_tr
                dd = np.abs(doy - r.date.dayofyear); dd = np.minimum(dd, 365 - dd)
                rs = res[dd <= 60]
                if len(rs) < 60: rs = res
                ks = np.arange(int(np.floor(mu - 25)), int(np.ceil(mu + 25)) + 1)
                # P(CLI <= k) = P(mu + eps < k + 0.5), eps ~ KDE of residuals
                cdf = norm.cdf((ks[:, None] + 0.5 - mu - rs[None, :]) / BW).mean(axis=1)
                out.append(dict(city=city, date=r.date, kind=kind, dec=dec, mu=mu, sd=float(np.std(rs)),
                                used_nbm=use_full, k0=int(ks[0]), cdf=json.dumps(np.round(cdf, 6).tolist()),
                                y=r[ycol]))
    o = pd.DataFrame(out)
    o.to_parquet(D / f"pred_{kind}_{dec}.parquet", index=False)
    return o


def prob_le(row, k):
    cdf = json.loads(row["cdf"]) if isinstance(row["cdf"], str) else row["cdf"]
    i = int(k) - row["k0"]
    if i < 0: return 0.0
    if i >= len(cdf): return 1.0
    return cdf[i]


if __name__ == "__main__":
    for kind, dec in [("high", "eve"), ("high", "morn"), ("low", "eve")]:
        o = run(kind, dec)
        o = o.dropna(subset=["y"])
        # calibration diagnostics: PIT and MAE
        pit = []
        for _, r in o.iterrows():
            pit.append(0.5 * (prob_le(r, r.y) + prob_le(r, r.y - 1)))
        o["pit"] = pit
        o["err"] = o.y - o.mu
        print(kind, dec, "n", len(o), "MAE", round(o.err.abs().mean(), 2), "bias", round(o.err.mean(), 2),
              "PIT deciles", np.histogram(o.pit, bins=10, range=(0, 1))[0] / len(o))
        print(o.groupby("city").err.agg(lambda x: x.abs().mean()).round(2).to_dict())
