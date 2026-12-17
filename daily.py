import datetime as dt
import json
import sys
import urllib.request

import numpy as np
import pandas as pd

MODE=sys.argv[1] if len(sys.argv)>1 else 'evening'   # evening: after NSE close, US not yet closed; morning: before open
BT=len(sys.argv)>2 and sys.argv[2]=='bt'
def get(sym):
    u=f'https://query1.finance.yahoo.com/v8/finance/chart/{sym}?period1=1000000000&period2=1896600000&interval=1d'
    for _ in range(3):
        try:
            r=json.load(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=30))['chart']['result'][0]; break
        except Exception as e: err=e
    else: raise err
    d=pd.to_datetime(r['timestamp'],unit='s').normalize()
    s=pd.Series(r['indicators']['quote'][0]['close'],index=d).dropna(); s=s[~s.index.duplicated(keep='last')]
    # Yahoo sometimes leaves the latest daily bar blank until well after the close. Outside market
    # hours, fill it from the feed's own last price so the model is not a session behind.
    mp=r['meta'].get('regularMarketPrice'); mt=r['meta'].get('regularMarketTime')
    if mp and mt:
        md=pd.Timestamp(pd.to_datetime(mt,unit='s',utc=True)).tz_convert('Asia/Kolkata').tz_localize(None).normalize()
        mins=now.hour*60+now.minute
        if md>s.index[-1] and (mins<9*60+15 or mins>=15*60+30):
            s.loc[md]=float(mp); s=s.sort_index()
    return s
now=dt.datetime.now(dt.timezone(dt.timedelta(hours=5,minutes=30))); today=pd.Timestamp(now.date())
n=get('%5ENSEI'); v=get('%5EINDIAVIX')
cut=today+pd.Timedelta(days=1) if (MODE=='evening' and now.hour*60+now.minute>=16*60) else today
n=n[n.index<cut]; v=v[v.index<cut]
us={k:get(s) for k,s in dict(spx='%5EGSPC',ndq='%5EIXIC',tnx='%5ETNX',dxy='DX-Y.NYB',fx='INR%3DX',oil='BZ%3DF').items()}
df=pd.DataFrame({'nifty':n}); df['vix']=v.reindex(df.index).ffill()
for k,s in us.items():
    s=s[s.index<today]   # never use today's partial US/FX/oil bar
    if MODE=='evening':  # US session of date t not closed yet: use date t-1 info
        s=s.copy(); s.index=s.index+pd.Timedelta(days=1)
        s=s[~s.index.duplicated(keep='last')]
    df[k]=s.reindex(df.index,method='ffill')
L=np.log(df.nifty); r=L.diff()
X=pd.DataFrame({'nifty_r1':r,'nifty_r5':L.diff(5),'dist50':np.log(df.nifty/df.nifty.rolling(50).mean()),'rv20':r.rolling(20).std()*np.sqrt(252)*100,
 'vix':df.vix,'vix_d':np.log(df.vix).diff(),'spx':np.log(df.spx).diff(),'ndq':np.log(df.ndq).diff(),'fx':np.log(df.fx).diff(),'oil':np.log(df.oil).diff(),'tnx':df.tnx.diff(),'dxy':np.log(df.dxy).diff()})
X['vix_rv']=X.vix-X.rv20
y1=L.shift(-1)-L; Td=(y1<=-.01)*1.; Tu=(y1>0)*1.
ok=X.notna().all(axis=1)&y1.notna(); Xa=X[ok]; live=X.iloc[[-1]]
from model import auc, close_levels, fit
from model import predict as pr

if BT:
    o=[];
    for yr in range(2017,2027):
        te=Xa.index.year==yr; tr=Xa.index<f'{yr}-01-01'; mu,sd=Xa[tr].mean(),Xa[tr].std(); Z=lambda d,mu=mu,sd=sd:((d-mu)/sd).clip(-5,5).values
        o.append(pd.DataFrame({'d':pr(fit(Z(Xa[tr]),Td[ok][tr].values),Z(Xa[te])),'u':pr(fit(Z(Xa[tr]),Tu[ok][tr].values),Z(Xa[te])),'yd':Td[ok][te].values,'yu':Tu[ok][te].values},index=Xa.index[te]))
    o=pd.concat(o); a=o[o.d>.25]
    print(MODE,'n',len(o),'AUC fall',round(auc(o.yd.values,o.d.values),3),'AUC up',round(auc(o.yu.values,o.u.values),3),'Brier fall',round(((o.d-o.yd)**2).mean(),4),'base',round(((o.yd.mean()-o.yd)**2).mean(),4))
    print('alerts P>25%:',len(a),f'({len(a)/len(o):.1%} of days) hit rate {a.yd.mean():.2f} vs base {o.yd.mean():.2f}; per year',a.groupby(a.index.year).size().to_dict()); sys.exit()
mu,sd=Xa.mean(),Xa.std(); Z=lambda d:((d-mu)/sd).clip(-5,5).values
pd_=float(pr(fit(Z(Xa),Td[ok].values),Z(live))[0]); pu=float(pr(fit(Z(Xa),Tu[ok].values),Z(live))[0])
last=float(df.nifty.iloc[-1]); vx=float(df.vix.iloc[-1])/100; sg=(Xa.vix/100/np.sqrt(252)); zq=np.quantile((y1[ok]/sg),[.05,.25,.5,.75,.95])
lv=close_levels(last,float(df.vix.iloc[-1]),zq)
base=float(Td[ok].mean());
flag='ALERT' if pd_>0.25 else ('elevated' if pd_>0.15 else 'normal')
asof=df.index[-1].date()
print(f"MODEL {MODE} | data as of Nifty close {asof} ({last:,.2f}), VIX {df.vix.iloc[-1]:.2f}")
print(f"Next session: P(fall >=1%) {pd_:.0%} (normal ~{base:.0%}) -> {flag}; P(up) {pu:.0%} (normal ~{float(Tu[ok].mean()):.0%}).")
print(f"Close levels 5/25/50/75/95%: {lv[0]:,} / {lv[1]:,} / {lv[2]:,} / {lv[3]:,} / {lv[4]:,}")
print(json.dumps({'mode':MODE,'asof':str(asof),'p_fall1':round(pd_,3),'p_up':round(pu,3),'alert':pd_>0.25}))
