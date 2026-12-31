"""Shares of the live signals in regular hours: the box and the 09:30 candle of IC Markets against those of the exchange (open5.py)."""
import json,sys,numpy as np,datetime as dt
from concurrent.futures import ProcessPoolExecutor
import backtest as B
from macro_terminal.orb import *
from macro_terminal.trading import in_hours,trades_on
L=[l.split()[0] for l in open('shares24.txt')]
def one(s):
    x=np.load(f'px24/{s}.npz')['x']; x=x[np.unique(x[:,0],return_index=True)[1]]; k=np.flatnonzero(np.isfinite(x[:,6]))
    x[:,6]=x[k[np.clip(np.searchsorted(k,np.arange(len(x)),'right')-1,0,None)],6]; bars=[b for b in map(B.bar,x) if in_hours(b.ts)]
    y={dt.datetime.fromtimestamp(r[0],dt.UTC):r[1:] for r in json.load(open(f'yf5/{s}.json')) if all(r[1:])}
    days={}; 
    for b in bars: days.setdefault(b.ts.astimezone(ORB_NEW_YORK.zone).date(),[]).append(b)
    a=[];c=[];use=[];err=[];gap=[]
    for d,p in days.items():
        o,e=session(d); box=[(t,y[t]) for t in (o+n*STEP for n in range(6)) if t in y]
        if not trades_on(d) or not box or p[0].ts!=o or len([b for b in p if b.ts<o+6*STEP])<5: continue
        H=max(v[1] for _,v in box); Lw=min(v[2] for _,v in box); own=[b for b in p if b.ts<o+6*STEP]; h,l=max(b.high for b in own),min(b.low for b in own)
        if abs((H+Lw)/(h+l)-1)>.03: gap.append(d); continue
        err.append(max(abs(H-h),abs(Lw-l))/(H-Lw) if H>Lw else 0); use.append(d); a+=p
        q=[Bar(b.ts,*(min(max(v,Lw),H) for v in b[1:5]),b.spread) for b in own]  # inside the box, and one candle reaches its ends
        f=y.get(o); q[0]=Bar(o,*(f or (q[0].close,)*4),q[1].spread); q[1]=q[1]._replace(high=H,low=Lw); c+=q+p[len(own):]
    if not use: return s,[],[],[],0
    r=lambda bb:[(t[0],t[-1],t[3]) for t in B.test(bb,use,ORB_NEW_YORK,B.SHARE)]
    return s,r(a),r(c),err,len(gap)
if __name__=='__main__':
    with ProcessPoolExecutor(6) as p: R=list(p.map(one,L))
    e=np.array([v for r in R for v in r[3]]); print('share days',len(e),'box differs >20%',round((e>.2).mean(),3),'>5%',round((e>.05).mean(),3),'scale left out',sum(r[4] for r in R))
    for n,i in(('IC Markets box',1),('exchange box',2)):
        t=[v for r in R for v in r[i]]; by={}
        for d,v,_ in t: by.setdefault(d.isocalendar()[:2],[]).append(v)
        print(n,len(t),'won',round(np.mean([v[2]!='loss' for v in t]),3),'avg',round(np.mean([v[1] for v in t]),4))
