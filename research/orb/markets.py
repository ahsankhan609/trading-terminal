"""The same rules on markets that trade almost 24 hours. python markets.py -> out5/, out15/"""
import pickle
from concurrent.futures import ProcessPoolExecutor
from engine import *
NAMES=dict(US100='Nasdaq 100',US500='S&P 500',GOLD='Gold',SILVER='Silver',WTI='WTI crude oil',BRENT='Brent crude oil')
# a night, buy and sell, as a part of the price: IC Markets, 30 December 2026. Minus: you are paid
NIGHT=dict(US100=(7.694/27628.4,.669/27628.4),US500=(2.049/7348.4,.178/7348.4),GOLD=(.51887/3525.19,-.34245/3525.19),SILVER=(.005963/40.472,-.00391/40.472),WTI=(-.00469/77.089,.02521/77.089),BRENT=(-.0509/86.895,.09681/86.895))
def prepare(sym,step):
    r=np.genfromtxt(HERE/'markets.csv',delimiter=',',dtype=None,encoding=None,names=['s','tf','ts','o','h','l','c','v','sp']); r=r[(r['s']==sym)&(r['tf']==f'{step}m')]
    x=np.array([r[k].astype(float) for k in ('ts','o','h','l','c','v','sp')]).T; x=x[np.argsort(x[:,0])]; x[:,6]=np.where((x[:,6]>0),x[:,6],np.nan); x[:,6]=np.where(np.isnan(x[:,6]),np.nanmedian(x[:,6]/x[:,4])*x[:,4],x[:,6])
    h=(x[:,0]//3600).astype(int); off={k:dt.datetime.fromtimestamp(k*3600,NY).utcoffset().total_seconds() for k in np.unique(h)}; loc=x[:,0]+np.array([off[k] for k in h])
    return x,((loc%86400)//60).astype(int),(loc//86400).astype(int),((loc+7*3600)//86400).astype(int)
def session(x,m,d,step,start,opened):
    days=[]; bx=[]; vols=[]
    for a in np.flatnonzero(m==start):
        day=str(dt.date(1970,1,1)+dt.timedelta(int(d[a])))
        b=int(np.searchsorted(x[:,0],x[a,0]+(960-start)*60)); n=30//step
        if day not in opened or b-a<4*n or m[a+n-1]!=start+30-step: continue
        v=x[a:a+n,5].sum(); usual=np.mean(vols[-14:]) if len(vols)>=14 else np.nan; vols.append(v)
        days.append((day,int(a),b)); bx.append((x[a:a+n,2].max(),x[a:a+n,3].min(),int(a)+n,b,v/usual,3))
    return days,bx
def one(job):
    sym,step=job; x,m,d,tday=prepare(sym,step); nv,nm,nd,_=load('NVDA.NAS',{}); opened={q[0] for q in nd}
    days,bx=session(x,m,d,step,570,opened); x0=x.copy(); x0[:,6]=0
    res={v.key:simulate(x0 if v.free else x,m,days,bx,v,NIGHT[sym],tday) for v in VARIANTS}
    other={500:('GOLD','SILVER'),540:('WTI','BRENT')}; alt={}
    if step==5:
        for s,w in other.items():
            if sym in w: q=session(x,m,d,step,s,opened); alt[s]=simulate(x,m,*q,VARIANTS[0],NIGHT[sym],tday)
    a=days[-30][1]; O=HERE/f'out{step}'; O.mkdir(exist_ok=True)
    pickle.dump(dict(sym=sym,name=NAMES[sym],days=len(days),first=days[0][0],splits=0,trades=res,alt=alt,bars=x[a:,:5],ts=x[:,0],spread=float(np.median(x[(m>=570)&(m<960)][:,6]/x[(m>=570)&(m<960)][:,4])*1e4),box={q[0]:b[:2]+(3,) for q,b in zip(days,bx)}),open(O/f'{sym}.pkl','wb'))
    return sym,step,len(days),days[0][0],len(x)
if __name__=='__main__':
    with ProcessPoolExecutor(6) as p:
        for r in p.map(one,[(s,t) for t in (5,15) for s in NAMES]): print(*r)
