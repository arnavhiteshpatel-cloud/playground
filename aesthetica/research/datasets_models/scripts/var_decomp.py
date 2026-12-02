import sys, numpy as np, pandas as pd
def decomp(R, name):
    X = R.values.astype(float)
    X = X[~np.isnan(X).any(axis=1)]
    n_r, n_f = X.shape
    gm = X.mean(); fm = X.mean(0); rm = X.mean(1)
    ss_f = n_r * ((fm - gm) ** 2).sum(); ss_r = n_f * ((rm - gm) ** 2).sum()
    ss_t = ((X - gm) ** 2).sum(); ss_e = ss_t - ss_f - ss_r
    ms_f = ss_f / (n_f - 1); ms_r = ss_r / (n_r - 1); ms_e = ss_e / ((n_f - 1) * (n_r - 1))
    var_f = max((ms_f - ms_e) / n_r, 0); var_r = max((ms_r - ms_e) / n_f, 0); var_e = ms_e
    tot = var_f + var_r + var_e
    icc1 = var_f / (var_f + var_r + var_e)            # ICC(2,1) absolute agreement single rater
    icck = var_f / (var_f + (var_r + var_e) / n_r)    # ICC(2,k)
    # consistency (rater mean removed): share of face variance after rater centering
    icc_c1 = var_f / (var_f + var_e)                  # ICC(3,1) consistency
    print(f"{name}: raters={n_r} faces={n_f} | var shares face={var_f/tot:.3f} rater-leniency={var_r/tot:.3f} residual(rater x face + noise)={var_e/tot:.3f} | ICC(2,1)={icc1:.3f} ICC(3,1)={icc_c1:.3f} ICC(2,k)={icck:.4f}")
root = sys.argv[1]
L = pd.read_csv(root + '/face_research_lab_london/london_faces_ratings.csv')
decomp(L[[c for c in L.columns if c.startswith('X')]], 'London (all raters)')
ra = pd.to_numeric(L.rater_age, errors='coerce')
decomp(L.loc[ra >= 18, [c for c in L.columns if c.startswith('X')]], 'London (raters >=18)')
for f in ['3dsk_women_att.csv', '3dsk_men_att.csv']:
    D = pd.read_csv(root + '/3dsk_face_set/' + f)
    decomp(D[[c for c in D.columns if c not in ('sex', 'sexpref', 'age')]], '3DSK ' + f)
