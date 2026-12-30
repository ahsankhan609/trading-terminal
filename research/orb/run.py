"""Every variant on every share. python run.py -> out/<share>.pkl"""
import pickle, sys, time
from concurrent.futures import ProcessPoolExecutor
from engine import *
OUT=HERE/'out'; OUT.mkdir(exist_ok=True)
def one(f):
    sym=f.stem; off=daily(sym.split('.')[0])
    x,m,days,sp=load(sym,off); bx=boxes(x,m,days,off,sym)
    x0=x.copy(); x0[:,6]=0; res={v.key:simulate(x0 if v.free else x,m,days,bx,v) for v in VARIANTS}
    a=days[-min(30,len(days))][1]
    pickle.dump(dict(sym=sym,days=len(days),first=days[0][0],splits=sp,trades=res,bars=x[a:,:5].astype('f8'),from_=a,
      ts=x[:,0],spread=float(np.median(x[:,6]/x[:,4])*1e4),box={d:b[:2]+(b[5],) for (d,_,_),b in zip(days,bx) if b}),open(OUT/f'{sym}.pkl','wb'))
    return sym
if __name__=='__main__':
    t=time.time(); fs=[f for f in sorted((HERE/'px').glob('*.npz')) if not (OUT/f'{f.stem}.pkl').exists() or '--all' in sys.argv]
    with ProcessPoolExecutor(5) as p: n=len(list(p.map(one,fs,chunksize=2)))
    print(n,'shares',round(time.time()-t),'s')
