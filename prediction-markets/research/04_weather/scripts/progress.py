import sys; sys.path.insert(0,'.')
import pandas as pd
from pm.http import _cache_path
from pm import kalshi
mk=pd.read_parquet('data/raw/04_weather/markets.parquet')
for c in ['open_time','close_time','settlement_ts']: mk[c]=pd.to_datetime(mk[c],utc=True,format='ISO8601')
live=mk[mk.close_time>=pd.Timestamp('2026-10-05',tz='UTC')]
ev=live.groupby(['series','event_ticker']).agg(o=('open_time','min'),c=('close_time','max')).reset_index()
done=0; per={}
for r in ev.itertuples():
    p={'start_ts':int(r.o.timestamp())-60,'end_ts':int(r.c.timestamp())+60,'period_interval':60}
    ok=_cache_path(f'{kalshi.BASE}/series/{r.series}/events/{r.event_ticker}/candlesticks',p).exists()
    per.setdefault(r.series,[0,0]); per[r.series][0]+=ok; per[r.series][1]+=1
print({k:v for k,v in per.items() if v[0]})
