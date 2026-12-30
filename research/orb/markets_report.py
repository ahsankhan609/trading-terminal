import pickle
from report import *
def row(z): return f"{z['n']:>6d}{rate(z):6.1f}%{100*z['be']/z['n']:4.0f}%{z['avg']:+8.3f}{z['t']:+6.1f}" if z else ' '*30
def f(a,q): return fast({k:v[q] for k,v in a.items()})
for step,cut in ((5,'2026-04-01'),(15,SPLIT)):
    R={s:pickle.load(open(HERE/f'out{step}'/f'{s}.pkl','rb')) for s in ('US100','US500','GOLD','SILVER','WTI','BRENT')}; print(f'\n{step}-MINUTE ENTRIES, halves at {cut}: n, win, BE, avg R, t   | all | before | after | worst')
    for k in ('yours','free'):
        for s,r in R.items(): a=pack(r['trades'][k]); print(f'{k:6s}{s:8s}',row(fast(a)),row(f(a,a['day']<cut)),row(f(a,a['day']>=cut)),round(a['r'].min(),1),' spread',round(r['spread'],2),'nights',round(100*a['night'].mean()),'%')
    print('variants: average R of each market, and all six together')
    for v in VARIANTS:
        A=[pack(r['trades'][v.key]) for r in R.values()]; j={k:np.concatenate([a[k] for a in A]) for k in A[0]}|{'mixed':1}; q=lambda w:fast({k:x if k=='mixed' else x[w] for k,x in j.items()})
        print(f'{v.name:44s}',' '.join(f"{a['r'].mean():+.3f}" for a in A),row(q(j['day']<cut)),row(q(j['day']>=cut)))
    for s,r in R.items():
        for m,t in r['alt'].items(): print('box at',f'{m//60:02d}:{m%60:02d}',s,row(fast(pack(t))))
