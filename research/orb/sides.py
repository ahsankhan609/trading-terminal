"""Buys and sells of the user's rules, for everything that was tested. Also: is a sell the exact mirror of a buy?"""
import pickle
from concurrent.futures import ProcessPoolExecutor
from report import *
def get(f):
    s=pickle.load(open(f,'rb')); T=s['trades']['yours']
    wrong=sum(not(((t.entry>t.hi and t.stop<t.entry<t.target) if t.side>0 else (t.entry<t.lo and t.target<t.entry<t.stop)) and abs(abs(t.target-t.entry)/abs(t.entry-t.stop)-1.5)<1e-6 and abs(t.stop-(t.hi+t.lo)/2)<1e-6) for t in T)
    return s['sym'],s['spread'],pack(T),wrong,len(T)
def row(a,q): z=fast({k:v if k=='mixed' else v[q] for k,v in a.items()}); return f"{z['n']:>7d}{rate(z):6.1f}%{100*z['be']/z['n']:4.0f}%{z['avg']:+7.3f}{z['t']:+5.1f}{z['pf']:5.2f}" if z else ''
def show(n,A,cut):
    a={k:np.concatenate([x[k] for x in A]) for k in A[0]}|{'mixed':1}
    for s,w in ((1,'BUY '),(-1,'SELL')): q=a['side']==s; print(f'{n:26s}{w}',row(a,q),' | before',row(a,q&(a['day']<cut)),' | after',row(a,q&(a['day']>=cut)))
if __name__=='__main__':
    with ProcessPoolExecutor(5) as p: R=[list(p.map(get,sorted((HERE/d).glob('*.pkl')),chunksize=c)) for d,c in (('out',6),('out5',1),('out15',1))]
    print('trades that break a rule (side of the box, stop at 50%, target 1.5R):',sum(r[3] for g in R for r in g),'of',sum(r[4] for g in R for r in g)); print('n, win, BE, avg R, t, profit factor')
    S=sorted(R[0],key=lambda r:r[1]); show('173 US shares',[r[2] for r in S],SPLIT); show('35 cheapest shares',[r[2] for r in S[:35]],SPLIT)
    for s in ('NVDA.NAS','TSLA.NAS'): show(s,[r[2] for r in S if r[0]==s],SPLIT)
    for g,cut,n in ((R[1],'2026-04-01','5m'),(R[2],SPLIT,'15m')):
        show('six markets '+n,[r[2] for r in g],cut)
        for s in ('US100','US500','GOLD','SILVER','WTI','BRENT'): show(f'  {s} {n}',[r[2] for r in g if r[0]==s],cut)
    for side,w in ((1,'buys'),(-1,'sells')):
        v=[fast({k:x[r[2]['side']==side] for k,x in r[2].items()}) for r in R[0]]; print('shares with a profit from',w,sum(z['avg']>0 for z in v if z),'of',len(v))
    # the market itself in these years
    for g,n in ((R[1],'5m'),(R[2],'15m')):
        for r in g: b=pickle.load(open(HERE/('out5' if n=='5m' else 'out15')/f'{r[0]}.pkl','rb')); d=sorted(b['box']); print(n,r[0],'middle of the box',d[0],round(sum(b['box'][d[0]][:2])/2,1),'->',d[-1],round(sum(b['box'][d[-1]][:2])/2,1),end='; ')
