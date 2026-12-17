import json
import sys
import urllib.request

import numpy as np
import pandas as pd

with open('daily_log.jsonl') as fh:
    rows=[json.loads(l) for l in fh if l.strip()] if __import__('os').path.exists('daily_log.jsonl') else []
if not rows: print('no daily log'); sys.exit()
d=pd.read_csv('ref/nifty_pe.csv',parse_dates=['date']).set_index('date').close
import io

try: d=pd.read_csv(io.StringIO(urllib.request.urlopen(urllib.request.Request('https://fairvalue.fyi/data/indices/nifty-50.csv',headers={'User-Agent':'Mozilla/5.0'}),timeout=40).read().decode()),parse_dates=['date']).set_index('date').close
except Exception as e: print('refresh failed',e)
out=[]
for r in rows:
    if r['mode']!='morning': continue            # score the real (morning) version; evening is prelim
    a=pd.Timestamp(r['asof']); nxt=d[d.index>a]
    if nxt.empty: continue
    ret=nxt.iloc[0]/d[a]-1; out.append((r['p_fall1'],r['p_up'],ret<=-0.01,ret>0))
if len(out)<20: print('scored',len(out),'(need 20+ for any statement)'); sys.exit()
o=np.array(out,dtype=float); base=0.109
print('scored',len(o),'morning forecasts; fall>=1% rate',o[:,2].mean().round(3),'| Brier fall',np.mean((o[:,0]-o[:,2])**2).round(4),'vs base',np.mean((base-o[:,2])**2).round(4),'| Brier up',np.mean((o[:,1]-o[:,3])**2).round(4),'vs',np.mean((o[:,3].mean()-o[:,3])**2).round(4))
