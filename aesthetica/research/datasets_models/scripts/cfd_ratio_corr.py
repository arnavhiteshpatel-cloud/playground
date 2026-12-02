import sys, pandas as pd, numpy as np
from scipy.stats import spearmanr
d = sys.argv[1]
mr = pd.read_csv(d + '/CFD-MR_US_Norming_Data.csv'); mr['set'] = 'CFD-MR'; mr['att'] = mr['R013_mean']
ci = pd.read_csv(d + '/CFD-I_US_Norming_Data.csv'); ci['set'] = 'CFD-I(US raters)'; ci['att'] = ci['R013B_mean']
df = pd.concat([mr, ci], ignore_index=True)
df = df[df['AgeSelf'] >= 18]
print('adult rows with AgeSelf>=18:', len(df), df.groupby(['set', 'GenderSelf']).size().to_dict())
feats = ['FaceShape', 'fWHR2', 'EyeSize', 'EyeShape', 'LipFullness', 'NoseShape', 'CheekboneProminence', 'FaceRoundness', 'ChinLength', 'MidfaceLength', 'PupilLipAsymmetry']
for g in ['F', 'M']:
    sub = df[df['GenderSelf'] == g]
    out = []
    for f in feats:
        x = sub[[f, 'att']].dropna()
        r, p = spearmanr(x[f], x['att'])
        out.append(f'{f}:{r:+.2f}(p={p:.3f},n={len(x)})')
    print(g, ' '.join(out))
