"""Currency pairs: what older prices teach, and whether it holds on newer ones. The rules are in rules.md. python forex.py, after backtest.py"""
import pathlib,pickle
from collections import defaultdict
import numpy as np
HERE=pathlib.Path(__file__).parent; F=pickle.loads((HERE/'forex.pkl').read_bytes()); DOLLAR=dict(JPY=162.97,CHF=.8746,CAD=1.4465,USD=1)
PAIRS=list(dict.fromkeys(k[0] for k in F)); SESSIONS=list(dict.fromkeys(k[1] for k in F))
def mean(q):
    """Trades, won, average, and t from the sums of weeks, because trades of one week move together."""
    if not q: return 0,0,0,0
    w=defaultdict(float); n=defaultdict(int); r=np.array([t[4] for t in q]); m=r.mean()
    for t in q: k=t[0].isocalendar()[:2]; w[k]+=t[4]; n[k]+=1
    e=np.array([w[k]-m*n[k] for k in w]); return len(q),np.mean([t[3]!='loss' for t in q]),m,m*len(q)/max((e**2).sum()**.5,1e-9)
say=lambda name,q:print(f'{name:34s}{len(q):7d} won {mean(q)[1]:5.1%} {mean(q)[2]:+.3f}R t {mean(q)[3]:+.1f}')
paid=lambda s,q:[(*t[:4],t[4]-7e-5*DOLLAR[s[3:]]/t[8]) for t in q]
def both(part,keys=None,fee=False): return [t for s in PAIRS for k in SESSIONS if keys is None or (s,k) in keys for t in (paid(s,F[s,k,part]) if fee else F[s,k,part])]
if __name__=='__main__':
    F=defaultdict(list,F)
    print('All pairs and sessions'); [say(n,both(p,fee=f)) for n,p,f in (('2012 to August 2025','old',False),('.. with the spread of FXCM','own',False),('since September 2025','new',False),('.. with 7 dollars a lot','new',True))]
    print('\nBy year'); q=both('old')+both('new'); [say(str(y),[t for t in q if t[0].year==y]) for y in sorted({t[0].year for t in q})]
    print('\nEach pair and session: learned | tested'); good=[]
    for s in PAIRS:
        for k in SESSIONS:
            a,b=mean(F[s,k,'old']),mean(F[s,k,'new']); pick=a[2]>0 and a[3]>2; good+=[(s,k)]*bool(pick)
            print(f"{s} {k:9s}{a[0]:7d} {a[2]:+.3f}R t {a[3]:+.1f} |{b[0]:6d} {b[2]:+.3f}R t {b[3]:+.1f}{'   chosen' if pick else ''}")
    print('\nChosen:',good or 'none')
    if good: say('learned',both('old',good)); say('tested',both('new',good)); say('tested, with 7 dollars a lot',both('new',good,True))
