import io
import urllib.request

import numpy as np
import pandas as pd

log=pd.read_csv('forecast_log.csv',parse_dates=['made_on','base_date','horizon_date'])
d=pd.read_csv('ref/nifty_pe.csv',parse_dates=['date']).set_index('date')
try:
    new=pd.read_csv(io.StringIO(urllib.request.urlopen(urllib.request.Request('https://fairvalue.fyi/data/indices/nifty-50.csv',headers={'User-Agent':'Mozilla/5.0'}),timeout=40).read().decode()),parse_dates=['date']).set_index('date'); d=new
except Exception as e: print('refresh failed, using cached',e)
for _,r in log.iterrows():
    h=r.horizon_date; px=d.close[d.index<=h]
    if px.index[-1]<h-pd.Timedelta(days=4): print(r.made_on.date(),'-> not yet due (last data',px.index[-1].date(),')'); continue
    a=float(px.iloc[-1]); y=np.log(a/r.base_close); qs=[(.05,r.q05),(.10,r.q10),(.25,r.q25),(.5,r.median),(.75,r.q75),(.9,r.q90),(.95,r.q95)]
    pin=np.mean([max(q*(a-v),(q-1)*(a-v)) for q,v in qs])
    print(f'{r.made_on.date()} due {h.date()}: actual {a:,.0f} ({np.expm1(y):+.1%}); forecast median {r.median:,.0f}; error {a/r.median-1:+.1%}; inside 25-75: {r.q25<=a<=r.q75}; inside 10-90: {r.q10<=a<=r.q90}; inside 5-95: {r.q05<=a<=r.q95}; mean pinball {pin:,.0f}')
