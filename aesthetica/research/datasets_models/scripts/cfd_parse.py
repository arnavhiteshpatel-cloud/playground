import sys, json, openpyxl, pandas as pd, numpy as np
src = sys.argv[1]; outdir = sys.argv[2]
wb = openpyxl.load_workbook(src, read_only=True, data_only=True)
summary = {}
for name in ['CFD U.S. Norming Data', 'CFD-MR U.S. Norming Data', 'CFD-I U.S. Norming Data', 'CFD-I INDIA Norming Data']:
    ws = wb[name]
    rows = list(ws.iter_rows(values_only=True))
    labels = rows[7]; sub = rows[8]
    cols = []
    for i, (l, s) in enumerate(zip(labels, sub)):
        if s is not None: c = s
        elif l is not None: c = l
        else:
            # sd column following a mean column
            c = (cols[-1][:-5] + '_sd') if cols and cols[-1].endswith('_mean') else f'col{i}'
        cols.append(str(c))
    data = [r for r in rows[9:] if r and r[0]]
    df = pd.DataFrame(data, columns=cols)
    df = df[[c for c in df.columns if not (c.startswith('col') and df[c].isna().all())]]
    df['GenderSelf'] = df['GenderSelf'].astype(str).str.strip()
    for c in df.columns[1:]:
        if c not in ('EthnicitySelf', 'GenderSelf'):
            df[c] = pd.to_numeric(df[c], errors='coerce')
    att = [c for c in df.columns if c.startswith('R013')]
    attm = [c for c in att if c.endswith('_mean')] or att
    agerated = [c for c in df.columns if c.startswith('R002')]
    agerated_m = [c for c in agerated if c.endswith('_mean')][0]
    n = len(df)
    s = {
        'n_models_rows': n,
        'gender_counts': df['GenderSelf'].value_counts().to_dict(),
        'ethnicity_counts': df['EthnicitySelf'].value_counts(dropna=False).astype(int).to_dict() if 'EthnicitySelf' in df else None,
        'AgeSelf_available': int(df['AgeSelf'].notna().sum()) if 'AgeSelf' in df else 0,
        'AgeSelf_min': float(df['AgeSelf'].min()) if 'AgeSelf' in df and df['AgeSelf'].notna().any() else None,
        'AgeSelf_max': float(df['AgeSelf'].max()) if 'AgeSelf' in df and df['AgeSelf'].notna().any() else None,
        'AgeSelf_lt18': int((df['AgeSelf'] < 18).sum()) if 'AgeSelf' in df else None,
        'AgeRated_min': float(df[agerated_m].min()), 'AgeRated_max': float(df[agerated_m].max()),
        'AgeRated_lt18': int((df[agerated_m] < 18).sum()), 'AgeRated_lt21': int((df[agerated_m] < 21).sum()),
        'AgeRated_lt25': int((df[agerated_m] < 25).sum()),
        'attractive_col': attm[0], 'attractive_min': float(df[attm[0]].min()), 'attractive_max': float(df[attm[0]].max()),
        'attractive_mean': float(df[attm[0]].mean()), 'attractive_n_nonnull': int(df[attm[0]].notna().sum()),
        'n_columns': int(df.shape[1]),
        'n_physical_cols': len([c for c in ['NoseWidth','NoseLength','LipThickness','FaceLength','FaceWidthCheeks','FaceWidthBZ','fWHR2','FaceShape','EyeDistance'] if c in df.columns]),
    }
    rn = [c for c in df.columns if c == 'RaterN']
    if rn:
        s['RaterN_min'] = float(df[rn[0]].min()); s['RaterN_median'] = float(df[rn[0]].median()); s['RaterN_max'] = float(df[rn[0]].max())
    summary[name] = s
    fn = name.replace(' ', '_').replace('.', '') + '.csv'
    df.to_csv(f'{outdir}/{fn}', index=False)
json.dump(summary, open(f'{outdir}/summary.json', 'w'), indent=1, default=str)
print(json.dumps(summary, indent=1, default=str))
