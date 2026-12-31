"""What to do with the second half after 1.5R. python trail.py, in data/orb, next to sessions.csv, px/ and out/.
Always: a half closed at 1R, stop of the rest at the entry. When 1.5R is reached while the session is open, the stop goes to 1R at once, and at the
close of every candle it follows by one of the rules below. The rest is closed at the end of the session. When 1.5R comes after the session, it is
closed there. Written before the results: chosen by the average of all markets and shares until 31 March 2026, seen on April to December 2026.
"""
from sessions import *
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
RULES={'target':'Closed at 1.5R (now)','b0.5':'0.5R behind the best price','b1':'1R behind','b1.5':'1.5R behind','a1':'1 ATR behind','a2':'2 ATR behind','a3':'3 ATR behind','g3':'Gives back at most a third','s6':'Low (high) of 6 candles','s12':'Low (high) of 12 candles','none':'Stop stays at 1R'}
def exits(O,H,L,C,S,A,i,side,stop,q,rule):
    """q: index of the first candle after the session. Returns last candle, R before costs, candle of 1R, whether 1.5R was reached, candle of that."""
    n=len(C); e=C[i]+(S[i] if side>0 else 0); r=(e-stop)*side; half=None; run=None; best=0; k=float(rule[1:]) if rule not in RULES or rule[1:].replace('.','').isdigit() else 0
    up=side>0
    for j in range(i+1,n):
        a=0 if up else S[j]; o,h,l,c=O[j]+a,H[j]+a,L[j]+a,C[j]+a; bad,good=(l,h) if up else (h,l); R=lambda p:(p-e)*side/r
        def end(p): return j,(R(p) if half is None else (half[1]+R(p))/2),half and half[0],run
        if (bad-stop)*side<=0: return end((min if up else max)(o,stop))
        g=R(good); best=max(best,g); better=max if up else min
        if half is None and g>=1-1e-9:
            half=(j,R(better(o,e+side*r))); stop=e
            if g<1.5-1e-9 and R(c)<=0: return end(e)
        if run is None and g>=1.5-1e-9:
            run=j
            if rule=='target' or j>=q: return end(better(o,e+side*1.5*r))
            stop=e+side*r
            if R(c)<=1: return end(stop)
        if run is not None:
            if j+1>=q: return end(c)
            if rule[0]=='b': t=e+side*(best-k)*r
            elif rule[0]=='a': t=e+side*best*r-side*k*A[j]
            elif rule[0]=='g': t=e+side*best*(1-1/3)*r
            elif rule[0]=='s': w=int(k); t=min(L[j-w+1:j+1]) if up else max(H[j-w+1:j+1])+S[j]
            else: t=stop
            if (t-stop)*side>0: stop=t
            if (c-stop)*side<=0: return end(c)
    return None
def cost(half,nights,mid,part,en,d): return (3 if half is not None else 2)/250+(mid+(nights-mid)/2)*part*en/d
def one(sym):
    out=[]
    if sym in MARKETS:
        m=market(sym,5); L=m.L; C=L['c']; buy,sell=NIGHT[sym]
        for ses,day,p,s,q,hi,lo,_ in m.sessions:
            q2=q if ses!='NewYork' else q+1; ready=True; last=0; n=0; stopat=10**9; most=2 if ses=='NewYork' else 99
            for i in range(s,min(q,len(C)-1)):
                side=1 if C[i]>hi else -1 if C[i]<lo else 0
                if not side: ready=True; continue
                if n and side!=last: ready=True
                if not ready: continue
                if n>=most or i>=stopat: break
                last=side; ready=False; n+=1; stop=(hi+lo)/2; en=C[i]+(L['sp'][i] if side>0 else 0); d=abs(en-stop); row=[]
                for rule in RULES:
                    z=exits(L['o'],L['h'],L['l'],C,L['sp'],L['atr'],i,side,stop,q2,rule)
                    if z is None: row=None; break
                    j,g,h,run=z; N=int(m.day[j]-m.day[i]); mid=int(m.day[h]-m.day[i]) if h is not None else N
                    row.append(g-cost(h,N,mid,buy if side>0 else sell,en,d))
                    if n==1 and most==2 and rule=='target' and run is not None: stopat=run
                if row: out.append((ses,day,side,row))
    else:
        from engine import load,daily
        f=next((HERE/'out').glob(f'{sym}.*pkl')); d_=pickle.load(open(f,'rb')); x,mi,days,_=load(f.stem,daily(sym))
        pc=np.r_[x[0,1],x[:-1,4]]; A=M.rma(np.maximum(x[:,2],pc)-np.minimum(x[:,3],pc),14).tolist(); O,H,L,C=(x[:,k].tolist() for k in (1,2,3,4)); S=x[:,6].tolist()
        ends={d:b for d,a,b in days}; no={d:dt.date.fromisoformat(d).toordinal() for d,_,_ in days}; idx=np.zeros(len(x),int)
        for d,a,b in days: idx[a:b]=no[d]
        for t in d_['trades']['yours']:
            row=[]
            for rule in RULES:
                z=exits(O,H,L,C,S,A,t.i,t.side,t.stop,ends[t.day],rule)
                if z is None: row=None; break
                j,g,h,run=z; N=int(idx[j]-idx[t.i]); mid=int(idx[h]-idx[t.i]) if h is not None else N
                row.append(g-cost(h,N,mid,.0598/360 if t.side>0 else -.0098/360,t.entry,abs(t.entry-t.stop)))
            if row: out.append(('NewYork',t.day,t.side,row))
    return sym,out
def show(name,q):
    a=np.array([t[3] for t in q]); early=np.array([t[1]<'2026-04' for t in q]); wk=np.array([hash(dt.date.fromisoformat(t[1]).isocalendar()[:2]) for t in q]); print(f'\n{name}: {early.sum()} and {(~early).sum()} trades')
    for k,(key,label) in enumerate(RULES.items()):
        s=f'  {label:30s}'
        for part in (early,~early):
            v=a[part,k]; dif=v-a[part,0]; u,inv=np.unique(wk[part],return_inverse=True); se=np.sqrt((np.bincount(inv,dif-dif.mean())**2).sum())/len(v); s+=f' | {v.mean():+.4f}R, against now {dif.mean():+.4f} (t {dif.mean()/max(se,1e-12):+.1f})'
        print(s)
if __name__=='__main__':
    import json
    syms=list(json.load(open(HERE/'../../backend/macro_terminal/orb_backtest.json'))['new-york'])
    with ProcessPoolExecutor(5) as p: R=dict(p.map(one,syms))
    pickle.dump(R,open(HERE/'trail.pkl','wb')); mk=[t for s in MARKETS for t in R[s]]
    show('Everything',[t for q in R.values() for t in q])
    for ses in SESSIONS: show(f'Six markets, {ses}',[t for t in mk if t[0]==ses])
    show('Gold, Asia',[t for t in R['GOLD'] if t[0]=='Asia']); show('Gold, London',[t for t in R['GOLD'] if t[0]=='London']); show('35 shares, New York',[t for s in R if s not in MARKETS for t in R[s]])
