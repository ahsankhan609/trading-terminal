"""The fifth of the shares with the smallest spread: does the rule hold in both periods?"""
from report import *
from concurrent.futures import ProcessPoolExecutor
if __name__=='__main__':
    with ProcessPoolExecutor(5) as p: R=list(p.map(share,sorted((HERE/'out').glob('*.pkl')),chunksize=4))
    R.sort(key=lambda r:r[3]); G=R[:35]; print('cheapest 35:',' '.join(r[4]['s'].split('.')[0] for r in G))
    row=lambda z:f"{z['n']:>8d}{rate(z):6.1f}%{z['avg']:+8.3f}{z['t']:+6.1f}"
    def j(rs,k,f): 
        a={q:np.concatenate([r[0][k][q] for r in rs]) for q in rs[0][0][k]}; q=f(a); return {u:v[q] for u,v in a.items()}|{'mixed':1}
    import report
    report.pick=lambda a,q:a
    for v in VARIANTS: print(f'{v.name:44s}',row(fast(j(G,v.key,PARTS['ideas']))),row(fast(j(G,v.key,PARTS['check']))))
    for s in ('TSLA.NAS','NVDA.NAS'):
        for k in ('yours','flat','mirror'): r=[r for r in R if r[4]['s']==s]; print(s,k,row(fast(j(r,k,PARTS['ideas']))),row(fast(j(r,k,PARTS['check']))))
    w=sorted(((float(r[0]['yours']['r'].min()),r[4]['s'],str(r[0]['yours']['day'][r[0]['yours']['r'].argmin()])) for r in R))[:6]; print('worst trades',w)
    n=[r for r in R if r[4]['s']=='NVDA.NAS'][0][0]['yours']; q=n['day']>='2026-12-07'; print('NVDA since 7 Dec',int(q.sum()),'trades',np.bincount(n['k'][q],minlength=3),'sum',n['r'][q].sum().round(1))
