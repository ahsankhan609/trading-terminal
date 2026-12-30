"""Adds up out/*.pkl: prints the comparison and writes page data. python report.py"""
import json, pickle, time
from collections import Counter, defaultdict
from engine import *
SPLIT='2025-07-01'; SHOW=20
names={x[0]:x[1] for x in json.load(open(HERE/'symbols.json'))}
def week(d): y,w,_=dt.date.fromisoformat(d).isocalendar(); return y*100+w
def rate(s): return 100*s['win']/max(1,s['win']+s['loss'])
PARTS={'all':lambda a:a['day']>'','ideas':lambda a:a['day']<SPLIT,'check':lambda a:a['day']>=SPLIT,'exact':lambda a:a['good']==3}
def pack(ts):
    ts=[t for t in ts if t.why!='open']; g=lambda q,ty=None:np.array([q(t) for t in ts],ty)
    return dict(day=g(lambda t:t.day,'U10'),week=g(lambda t:week(t.day),int),r=g(lambda t:t.r,float),side=g(lambda t:t.side,int),no=g(lambda t:t.no,int),good=g(lambda t:t.good,int),
      k=g(lambda t:{'win':0,'loss':1,'be':2}[kind(t)],int),j=g(lambda t:t.j,int),night=g(lambda t:t.nights>0,bool),lev=g(lambda t:t.lev,float),far=g(lambda t:abs(t.entry-t.stop)>t.hi-t.lo,bool))
def pick(a,q): return {k:v[q] for k,v in a.items()}
def fast(a):
    r=a['r']
    if not len(r): return None
    _,w=np.unique(a['week'],return_inverse=True); v=np.bincount(w,r); n=np.bincount(a['k'],minlength=3); up,dn=r[r>0].sum(),-r[r<0].sum(); c=np.r_[0,np.cumsum(r[np.argsort(a['day'] if 'mixed' in a else a['j'],kind='stable')])]
    side=lambda s:[int(q) for q in np.bincount(a['k'][a['side']==s],minlength=3)]
    def one(s):
        q=a['side']==s; x=r[q]; w=np.unique(a['week'][q],return_inverse=True)[1]; v=np.bincount(w,x) if len(x) else x; return [float(x.mean()),float(v.mean()/(v.std(ddof=1)/len(v)**.5)) if len(v)>2 and v.std() else 0,float(x.sum())] if len(x) else [None,None,0]
    return dict(bu=one(1),se=one(-1),n=len(r),win=int(n[0]),loss=int(n[1]),be=int(n[2]),buy=side(1),sell=side(-1),avg=float(r.mean()),sum=float(r.sum()),pf=float(up/dn) if dn else None,dd=float((np.maximum.accumulate(c)-c).max()),
      worst=float(r.min()),t=float(v.mean()/(v.std(ddof=1)/len(v)**.5)) if len(v)>2 and v.std() else 0,night=float(a['night'].mean()),lev=float(np.median(a['lev'])))
def curve(a,months):
    c=np.zeros(len(months)); np.add.at(c,np.searchsorted(months,a['day'].astype('U7')),a['r']); return [round(float(q),1) for q in np.cumsum(c)]
MONTHS=[f'{y}-{m:02d}' for y in range(2023,2027) for m in range(1,13)][2:]
def share(f,cut=SPLIT):
    parts={'all':lambda a:a['day']>'','ideas':lambda a:a['day']<cut,'check':lambda a:a['day']>=cut}
    s=pickle.load(open(f,'rb')); A={k:pack(q) for k,q in s['trades'].items()}; b=s['bars']; days=sorted(s['box'])[-SHOW:]; ts=s['ts']
    lo=dt.datetime.fromisoformat(days[0]+'T00:00').replace(tzinfo=NY).timestamp(); b=b[b[:,0]>=lo]; T0=float(b[0,0])
    return A,s['days'],s['splits'],s['spread'],dict(s=s['sym'],name=s.get('name') or names.get(s['sym'],'').replace(' CFD',''),first=s['first'],sp=s['spread'],
      st={k:{p:fast(pick(a,q(a))) for p,q in parts.items()} for k,a in A.items()},t0=T0,b=[[int((r[0]-T0)//300),*[round(float(z),2) for z in r[1:5]]] for r in b],box=[[d,round(float(s['box'][d][0]),2),round(float(s['box'][d][1]),2)] for d in days],
      tr={k:[[t.day,t.side,t.no,int(ts[t.i]),round(float(t.entry),2),round(float(t.stop),2),round(float(t.target),2),int(ts[t.j]),round(float(t.exit),2),t.why,round(float(t.r),2)] for t in q if t.day>=days[0]] for k,q in s['trades'].items() if k not in('mirror','free')})
def clean(o):
    if isinstance(o,float): return round(o,3)
    if isinstance(o,dict): return {k:clean(v) for k,v in o.items()}
    if isinstance(o,list): return [clean(v) for v in o]
    return o
if __name__=='__main__':
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(5) as p: R=list(p.map(share,sorted((HERE/'out').glob('*.pkl')),chunksize=4))
    join=lambda k,sel=lambda i:True:{q:np.concatenate([r[0][k][q] for i,r in enumerate(R) if sel(i)]) for q in R[0][0][k]}|{'mixed':1}
    pick=lambda a,q:{k:v[q] for k,v in a.items() if k!='mixed'}|{'mixed':1}
    all_={v.key:join(v.key) for v in VARIANTS}; total={k:{p:fast(pick(a,f(a))) for p,f in PARTS.items()} for k,a in all_.items()}
    print(len(R),'shares',sum(r[1] for r in R),'share days; scaled for splits:',[(r[4]['s'],r[2]) for r in R if r[2]])
    row=lambda z:f"{z['n']:>9d}{rate(z):6.1f}%{100*z['be']/z['n']:5.0f}%{z['avg']:+8.3f}{z['t']:+6.1f}" if z else ' '*35
    print(f"{'n, win rate, BE, avg R, t':44s}{'to Jun 2025':>34s}{'since Jul 2025':>34s}{'exact boxes, 58 days':>34s}")
    for v in VARIANTS: print(f'{v.name:44s}'+''.join(row(total[v.key][p]) for p in ('ideas','check','exact')))
    y=all_['yours']
    for n,q in dict(buy=y['side']>0,sell=y['side']<0,first=y['no']==1,second=y['no']==2,overnight=y['night'],sameday=~y['night'],**{Y:np.char.startswith(y['day'],Y) for Y in ('2023','2024','2025','2026')}).items(): print(f'  {n:42s}',row(fast(pick(y,q))))
    sp=np.array([r[3] for r in R]); o=np.argsort(sp); 
    for i,g in enumerate(np.array_split(o,5)):
        g=set(g.tolist()); z=[join(k,lambda i:i in g) for k in ('yours','free')]; print(f'  spread group {i+1} ({min(sp[list(g)]):.1f} to {max(sp[list(g)]):.1f} of 0.01%)',row(fast(z[0])),'without costs',row(fast(z[1])))
    a=total['yours']['all']; print({k:a[k] for k in ('n','win','loss','be','avg','sum','pf','worst','t','night','lev')},'below -2R:',int((y['r']<-2).sum()),'below -5R:',int((y['r']<-5).sum()))
    d,w=np.unique(y['day'],return_inverse=True); c=np.bincount(w,y['r']); print('worst day, all shares',d[c.argmin()],round(c.min(),1),'R')
    st=[r[4]['st']['yours'] for r in R]; print('shares above 0:',sum(z['all']['avg']>0 for z in st),'above .1:',[(r[4]['s'],z['all']['n'],round(z['all']['avg'],3),round(z['all']['t'],1)) for r,z in zip(R,st) if z['all']['avg']>.1],'highest t',max((round(z['all']['t'],1),r[4]['s']) for r,z in zip(R,st)))
    print('NVDA',next({p:(z[p]['n'],round(rate(z[p]),1),round(z[p]['avg'],3),round(z[p]['t'],1)) for p in z} for r,z in zip(R,st) if r[4]['s']=='NVDA.NAS'))
    b=np.array([(z['ideas']['avg'],z['check']['avg']) for z in st if z['ideas'] and z['check'] and z['ideas']['n']>200]); o=np.argsort(-b[:,0])[:len(b)//5]; print('best fifth to Jun 2025:',b[o,0].mean().round(3),'the same after:',b[o,1].mean().round(3),'all after:',b[:,1].mean().round(3),'correlation',np.corrcoef(b.T)[0,1].round(2),len(b))
    groups=[dict(name=f'{len(R)} US shares',step=300,labels=['Mar 2023 – Jun 2025','Jul 2025 – Dec 2026'],months=MONTHS,total=total,curve={k:curve(a,MONTHS) for k,a in all_.items()},shares=[r[4] for r in R])]
    for step,cut,first,name,labels in ((5,'2026-04-01',28,'Indices, metals, oil','Jul 2025 – Mar 2026|Apr – Dec 2026'),(15,SPLIT,0,'Indices, metals, oil: 15-minute entries since 2023','Mar 2023 – Jun 2025|Jul 2025 – Dec 2026')):
        G=[share(HERE/f'out{step}'/f'{s}.pkl',cut) for s in ('US100','US500','GOLD','SILVER','WTI','BRENT')]; M=MONTHS[max(0,first-1):]
        A={v.key:{q:np.concatenate([g[0][v.key][q] for g in G]) for q in G[0][0][v.key]}|{'mixed':1} for v in VARIANTS}
        W={'all':lambda a:a['day']>'','ideas':lambda a:a['day']<cut,'check':lambda a:a['day']>=cut}
        groups.append(dict(name=name,step=step*60,labels=labels.split('|'),months=M,total={k:{p:fast(pick(a,q(a))) for p,q in W.items()} for k,a in A.items()},curve={k:curve(a,M) for k,a in A.items()},shares=[g[4] for g in G]))
    data=dict(variants=[dict(key=v.key,name=v.name) for v in VARIANTS],groups=groups,filters=json.load(open(HERE/'filters.json'))['test'])
    raw=json.dumps(clean(data),separators=(',',':')); lib=open(HERE.parent.parent/'app/node_modules/lightweight-charts/dist/lightweight-charts.standalone.production.js',encoding='utf-8').read()
    page=open(HERE/'page.html',encoding='utf-8').read().replace('/*LIB*/',lib.replace('</script','<\\/script')).replace('/*DATA*/',raw.replace('</','<\\/'))
    open(HERE/'orb.html','w',encoding='utf-8').write(page); print('page',round(len(page)/1e6,1),'MB')
