import sys, os, json, glob, hashlib
import numpy as np, pandas as pd, cv2
root = sys.argv[1]
info = pd.read_csv(os.path.join(root, 'london_faces_info.csv'), dtype={'face_id': str})
raw = open(os.path.join(root, 'london_faces_ratings.csv'), 'rb').read()
nl = {'crlf': raw.count(b'\r\n'), 'cr_only': raw.count(b'\r') - raw.count(b'\r\n'), 'lf': raw.count(b'\n')}
rat = pd.read_csv(os.path.join(root, 'london_faces_ratings.csv'))
face_cols = [c for c in rat.columns if c.startswith('X')]
ids_rat = sorted(c[1:] for c in face_cols)
ids_info = sorted(info.face_id.str.zfill(3))
out = {}
out['newline_counts'] = nl
out['info_rows'] = len(info)
out['subject_age'] = {'min': int(info.face_age.min()), 'max': int(info.face_age.max()), 'median': float(info.face_age.median()), 'n_under_18': int((info.face_age < 18).sum()), 'n_missing': int(info.face_age.isna().sum())}
out['subject_gender'] = info.face_gender.value_counts().to_dict()
out['subject_ethnicity'] = info.face_eth.value_counts().to_dict()
out['ratings_rows_raters'] = len(rat)
out['ratings_face_columns'] = len(face_cols)
out['face_ids_in_ratings_not_info'] = sorted(set(ids_rat) - set(ids_info))
out['face_ids_in_info_not_ratings'] = sorted(set(ids_info) - set(ids_rat))
R = rat[face_cols].apply(pd.to_numeric, errors='coerce')
vals = R.values[~np.isnan(R.values)]
out['rating_values'] = {'min': float(vals.min()), 'max': float(vals.max()), 'n_ratings': int(vals.size), 'unique': sorted(set(np.unique(vals).tolist()))}
out['ratings_per_face'] = {'min': int(R.notna().sum().min()), 'median': float(R.notna().sum().median()), 'max': int(R.notna().sum().max())}
out['ratings_per_rater'] = {'min': int(R.notna().sum(1).min()), 'median': float(R.notna().sum(1).median()), 'max': int(R.notna().sum(1).max())}
out['rater_sex'] = rat.rater_sex.value_counts(dropna=False).to_dict()
out['rater_sexpref'] = rat.rater_sexpref.value_counts(dropna=False).to_dict()
ra = pd.to_numeric(rat.rater_age, errors='coerce')
out['rater_age'] = {'min': float(ra.min()), 'max': float(ra.max()), 'median': float(ra.median()), 'n_missing': int(ra.isna().sum()), 'n_under_18': int((ra < 18).sum())}
# split-half reliability of face means (random rater halves, Spearman-Brown)
rng = np.random.default_rng(0); rs = []
for _ in range(200):
    idx = rng.permutation(len(R)); a = R.iloc[idx[:len(R)//2]].mean(); b = R.iloc[idx[len(R)//2:]].mean()
    r = np.corrcoef(a, b)[0, 1]; rs.append(2*r/(1+r))
out['split_half_reliability_spearman_brown'] = {'mean': float(np.mean(rs)), 'sd': float(np.std(rs))}
# mean inter-rater agreement proxy: mean per-rater correlation with leave-one-out mean
m = R.mean()
cors = []
for i in range(len(R)):
    row = R.iloc[i]; ok = row.notna()
    if ok.sum() >= 10 and row[ok].std() > 0:
        loo = (m[ok]*R[ok.index[ok]].notna().sum() - row[ok]) / (R[ok.index[ok]].notna().sum() - 1)
        cors.append(np.corrcoef(row[ok], loo)[0, 1])
out['rater_vs_loo_mean_corr'] = {'median': float(np.nanmedian(cors)), 'p10': float(np.nanpercentile(cors, 10)), 'p90': float(np.nanpercentile(cors, 90)), 'n_raters': len(cors)}
fm = m.rename(lambda c: c[1:])
out['face_mean_rating'] = {'min': float(fm.min()), 'max': float(fm.max()), 'mean': float(fm.mean())}
# images
img = {}
bad = []
for d in sorted(glob.glob(os.path.join(root, 'images', '*'))):
    files = sorted(glob.glob(os.path.join(d, '*.jpg')))
    shapes = set()
    for f in files:
        im = cv2.imread(f)
        if im is None: bad.append(f); continue
        shapes.add(im.shape)
    img[os.path.basename(d)] = {'n_jpg': len(files), 'shapes': sorted(str(s) for s in shapes), 'n_tem': len(glob.glob(os.path.join(d, '*.tem')))}
out['images'] = img; out['unreadable_images'] = bad
# tem check
tems = sorted(glob.glob(os.path.join(root, 'images', 'neutral_front', '*.tem')))
first = open(tems[0]).read().split('\n')
out['tem_first_line_npoints'] = first[0].strip()
# sha256 manifest
man = {}
for f in sorted(glob.glob(os.path.join(root, '*.*'))):
    if os.path.isfile(f): man[os.path.basename(f)] = hashlib.sha256(open(f, 'rb').read()).hexdigest()
out['sha256_top_level_files'] = man
json.dump(out, open(os.path.join(root, 'verification.json'), 'w'), indent=1, default=str)
print(json.dumps({k: v for k, v in out.items() if k != 'sha256_top_level_files'}, indent=1, default=str))
