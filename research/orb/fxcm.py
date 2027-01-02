"""Older prices of ten currency pairs, from the public archive of FXCM (candledata.fxcorporate.com). python fxcm.py -> data/orb/fxcm/

IC Markets has 5-minute candles only since the end of August 2025. FXCM has 1-minute candles with the prices to buy and to sell at, one file
a week, in UTC. They are kept as 5-minute candles in the columns of load.py: the prices to sell at, no volume, and the spread at the
end. Files that are already there are not asked for again. Dukascopy, the first choice, cannot be reached from this computer.
"""
import csv,datetime as dt,gzip,io,pathlib,sys,time,urllib.error,urllib.request
from concurrent.futures import ProcessPoolExecutor
import numpy as np
HERE=pathlib.Path(__file__).parent; OUT=HERE/'fxcm'; URL='https://candledata.fxcorporate.com/m1/{}/{}/{}.csv.gz'
PAIRS='EURUSD GBPUSD AUDUSD USDCHF USDCAD EURJPY GBPJPY AUDJPY CHFJPY CADJPY'.split(); YEARS=range(2012,2026); NAME={'User-Agent':'forex-candle-loader/1.0'}; LAST=35  # week of 2025: IC Markets takes over
def week(sym,y,w):
    """1-minute rows of a week, or None when there is no such file."""
    for wait in (1,3,8,None):
        try: raw=urllib.request.urlopen(urllib.request.Request(URL.format(sym,y,w),headers=NAME),timeout=20).read(); break
        except urllib.error.HTTPError as e:
            if e.code==404: return None
            if e.code==403: raise  # refused, which is not the same as missing
        except OSError: pass
        if wait is None: raise RuntimeError(f'{sym} {y} week {w} could not be loaded')
        time.sleep(wait)
    data=gzip.decompress(raw); text=data.decode('utf-16' if data[:2] in (b'\xff\xfe',b'\xfe\xff') else 'utf-8-sig').replace('\0','')
    return [(dt.datetime.strptime(r[0][:19],'%m/%d/%Y %H:%M:%S').replace(tzinfo=dt.UTC).timestamp(),*map(float,r[1:9])) for r in csv.reader(io.StringIO(text)) if len(r)>=9 and r[0][:1].isdigit()]
def fives(rows):
    x=np.array(sorted(set(rows))); x=x[np.unique(x[:,0],return_index=True)[1]]; k=x[:,0]//300; a=np.flatnonzero(np.r_[True,np.diff(k)>0]); b=np.r_[a[1:],len(x)]
    return np.column_stack([k[a]*300,x[a,1],np.maximum.reduceat(x[:,2],a),np.minimum.reduceat(x[:,3],a),x[b-1,4],np.zeros(len(a)),np.maximum(x[b-1,8]-x[b-1,4],0)])
def year(job):
    sym,y=job; f=OUT/f'{sym}_{y}.npz'
    if f.exists(): return
    rows=[]; gone=[]
    for w in range(1,LAST+1 if y==2025 else 54):
        r=week(sym,y,w)
        if r is None: gone.append(w)
        else: rows+=r
    if not rows: print(sym,y,'nothing',flush=True); return
    x=fives(rows); np.savez_compressed(f,x=x,gone=gone); print(sym,y,len(x),'candles, no file for weeks',gone,flush=True)
if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    with ProcessPoolExecutor(6) as p: list(p.map(year,[(s,y) for y in reversed(YEARS) for s in PAIRS]))
    print('done')
