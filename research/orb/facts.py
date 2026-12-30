"""What was known at each signal of the user's rules. python facts.py -> facts_<set>.npz"""
import pickle, sys, time
from concurrent.futures import ProcessPoolExecutor
from engine import *
import markets
F=['trend20','trend50','gap','box','first','vol','minute','beyond','strong','quiet','spread','index','side','no','gapsize']
def prepare(sym,step):
    x=np.loadtxt(HERE/f'mk_{sym}_{step}m.csv',delimiter=','); x=x[np.argsort(x[:,0])]; x[:,6]=np.where(x[:,6]>0,x[:,6],np.nan); x[:,6]=np.where(np.isnan(x[:,6]),np.nanmedian(x[:,6]/x[:,4])*x[:,4],x[:,6])
    h=(x[:,0]//3600).astype(int); off={k:dt.datetime.fromtimestamp(k*3600,NY).utcoffset().total_seconds() for k in np.unique(h)}; loc=x[:,0]+np.array([off[k] for k in h])
    return x,((loc%86400)//60).astype(int),(loc//86400).astype(int),((loc+7*3600)//86400).astype(int)
def index():
    x,m,d,_=prepare('US500',15); o=np.full(len(x),np.nan); last=np.nan; day=None
    for i in range(len(x)):
        if m[i]==570: last=x[i,1]; day=d[i]
        if d[i]==day and 570<=m[i]<960: o[i]=x[i,4]/last-1
    return x[:,0]+900,o
def one(job):
    kind,name=job
    if kind=='shares':
        s=pickle.load(open(HERE/'out'/f'{name}.pkl','rb')); x,m,days,_=load(name,daily(name.split('.')[0])); step=5; T,I=index()
    else:
        step=int(kind[1:]); s=pickle.load(open(HERE/f'out{step}'/f'{name}.pkl','rb')); x,m,d,_=prepare(name,step); _,nm,nd,_=load('NVDA.NAS',{}); days,_=markets.session(x,m,d,step,570,{q[0] for q in nd})
    O=np.array([x[a,1] for _,a,b in days]); H=np.array([x[a:b,2].max() for _,a,b in days]); L=np.array([x[a:b,3].min() for _,a,b in days]); C=np.array([x[b-1,4] for _,a,b in days])
    if kind=='shares': # official prices: the 09:30 candle of IC Markets is missing
        off=daily(name.split('.')[0])
        for q,(day,_,_) in enumerate(days):
            if day in off: O[q],H[q],L[q],C[q]=off[day][:4]
    pc=np.r_[np.nan,C[:-1]]; tr=np.fmax(H,pc)-np.fmin(L,pc); at={}; vols=[]
    for q,(day,a,b) in enumerate(days):
        n=int((m[a:b]<600).sum()); v=x[a:a+n,5].sum(); vu=np.mean(vols[-14:]) if len(vols)>=14 else np.nan; vols.append(v)
        if q>=50: at[day]=(q,a,n,v/vu,tr[q-14:q].mean(),C[q-20:q].mean(),C[q-50:q].mean())
    rows=[]; meta=[]
    for t in s['trades']['yours']:
        if t.why=='open' or t.day not in at: continue
        q,a,n,rv,atr,m20,m50=at[t.day]; z=t.side; R=t.hi-t.lo; e=x[t.i,4]; g=(O[q]-pc[q])/atr; ix=np.nan
        if kind=='shares':
            k=np.searchsorted(T,x[t.i,0]+300,side='right')-1
            if k>=0 and x[t.i,0]+300-T[k]<1800: ix=I[k]*z*100
        rows.append((z*(pc[q]-m20)/atr,z*(pc[q]-m50)/atr,z*g,R/atr,z*(x[a+n-1,4]-O[q])/R,rv,m[t.i]+step,(e-H[q-1] if z>0 else L[q-1]-e)/atr,(e-t.hi if z>0 else t.lo-e)/R,(H[q-1]-L[q-1])/atr,x[t.i,6]/abs(t.entry-t.stop),ix,z,t.no,abs(g)))
        y,w,_=dt.date.fromisoformat(t.day).isocalendar(); meta.append((t.day,y*100+w,t.r,{'win':0,'loss':1,'be':2}[kind_(t)],name))
    return np.array(rows,float).reshape(-1,len(F)),meta
from engine import kind as kind_
if __name__=='__main__':
    t0=time.time(); sets={'shares':[('shares',f.stem) for f in sorted((HERE/'out').glob('*.pkl'))],'m5':[('m5',s) for s in markets.NAMES],'m15':[('m15',s) for s in markets.NAMES]}
    with ProcessPoolExecutor(5) as p:
        for k,j in sets.items():
            R=list(p.map(one,j,chunksize=4 if k=='shares' else 1)); M=[z for r in R for z in r[1]]
            np.savez_compressed(HERE/f'facts_{k}.npz',x=np.vstack([r[0] for r in R]),day=np.array([z[0] for z in M]),week=np.array([z[1] for z in M]),r=np.array([z[2] for z in M]),k=np.array([z[3] for z in M]),s=np.array([z[4] for z in M])); print(k,len(M),round(time.time()-t0),'s',flush=True)
