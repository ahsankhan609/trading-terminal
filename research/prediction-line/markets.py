import json, sys, numpy as np
from line import *
z=np.load("dump2.npz"); COST={"GOLD":2e-4}; BASE={"index":2e-4,"metals":5e-4,"energy":5e-4,"share":5e-4}
def fast(c,lo,hi,t):
    c,u,d=c.tolist(),(c*np.exp(lo*(1+.5*t))).tolist(),(c*np.exp(hi*(1-.5*t))).tolist(); s=1; cur=None; out=[]
    for x,a,b in zip(c,u,d):
        if cur is not None and ((x<cur) if s==1 else (x>cur)): s=-s; cur=None
        new=a if s==1 else b
        cur=new if cur is None else (max(cur,new) if s==1 else min(cur,new)); out.append(s)
    return np.array(out)
def walk(kind):
    n=len(z[kind+"_day"]); W=np.full((n,3,3),np.nan)   # combined chance needs row x horizon x model
    lo=np.full((n,3),np.nan); hi=lo.copy(); day=z[kind+"_day"]
    if kind=="index":
        old=np.load("dump.npz"); assert (old["symbol"]==z["index_symbol"]).all() and (old["day"]==day).all()
        for h in(1,2,3):
            q=np.load(f"walk{h}.npz")["out"]; W[:,h-1]=q[:,:,0]
            if h==3: lo,hi=q[:,:,1].astype(float),q[:,:,2].astype(float)
        return W,lo,hi
    for h in(1,2,3):
        L=np.load(f"w2_{kind}_{h}_logistic.npz"); W[:,h-1,0]=L["chance"]
        if h==3: lo[:,0],hi[:,0]=L["low"],L["high"]
        for y in range(2013,2027):
            now=(day>=np.datetime64(f"{y}-01-01"))&(day<np.datetime64(f"{y+1}-01-01")); q=np.load(f"w2_{kind}_{h}_{y}.npz")
            for m,name in((1,"both"),(2,"trees")):
                W[now,h-1,m]=q[name+"_chance"]
                if h==3: lo[now,m],hi[now,m]=q[name+"_low"],q[name+"_high"]
    return W,lo,hi
def group(kind,symbols,title,check=True):
    W,lo3,hi3=walk(kind); day,place=z[kind+"_day"],z[kind+"_symbol"]; names=list(z[kind+"_symbols"])
    if check:
        st={k:v for k,v in zip(z["st_key"],z["st"]) if k.startswith(kind+"/")}; diff=[]
        for k,v in st.items():
            _,s,d,h,m=k.split("/"); r=np.flatnonzero((place==names.index(s))&(day==np.datetime64(d))); diff.append(abs(W[r[0],int(h)-1,int(m)-1]-v))
        if diff: print(kind,"matches stored: n",len(diff),"max diff",f"{max(diff):.1e}")
    parts=[]; bad=0
    for x in symbols:
        r=np.flatnonzero((place==names.index(x))&(day>=np.datetime64("2013-01-01")))
        ok=~np.isnan(W[r]).any((1,2))&~np.isnan(lo3[r]).any(1); bad+=(~ok).sum(); r=r[ok]
        if len(r)<2: continue
        D,C=z[f"{kind}/{x}/day"],z[f"{kind}/{x}/close"]; at=np.searchsorted(D,day[r]); assert (D[at]==day[r]).all()
        mv=np.r_[np.nan,np.diff(np.log(C))]; sd=np.array([np.nanstd(mv[max(1,i-59):i+1]) for i in at])*sqrt(3)*1.2816; e=ema(C,20)[at]; s2=sma(C,200)[at]
        ch=W[r].mean((1,2)); T=np.clip((ch-.5)/.1,-1,1); lo,hi=lo3[r].mean(1),hi3[r].mean(1)
        for a,b in zip(np.r_[0,np.flatnonzero(np.diff(at)>1)+1],np.r_[np.flatnonzero(np.diff(at)>1)+1,len(at)]):
            if b-a>=40: q=slice(a,b); parts.append((x,day[r][q],C[at[q]],lo[q],hi[q],T[q],sd[q],e[q],s2[q],COST.get(x,BASE[kind])))
    sides={"hold":lambda p,t:np.ones(len(p[2]),int),"guard":lambda p,t:fast(p[2],p[3],p[4],t),"balance":lambda p,t:cross(p[2],p[7]*np.exp(-t*(p[4]-p[3])/2))[0],
           "plain":lambda p,t:fast(p[2],-p[6],p[6],0*t),"ema":lambda p,t:cross(p[2],p[7])[0],"sma":lambda p,t:cross(p[2],p[8])[0]}
    days=np.unique(np.concatenate([p[1][1:] for p in parts])); ix=[np.searchsorted(days,p[1][1:]) for p in parts]; cnt=np.bincount(np.concatenate(ix),minlength=len(days))
    def avg(gs): return np.bincount(np.concatenate(ix),np.concatenate(gs),minlength=len(days))/cnt
    S={k:[f(p,p[5]) for p in parts] for k,f in sides.items()}; G={(k,f):avg([pnl(s,p[2],p[9],flat=f) for s,p in zip(S[k],parts)]) for k in S for f in(False,True)}
    yrs=len(days)/ (( days[-1]-days[0]).astype(int)/365.25); an=lambda g:(stats(g)["cagr"] if abs(yrs-252)<8 else np.prod(1+g)**(yrs/len(g))-1); sh=lambda g:g.mean()/g.std()*sqrt(yrs)
    N=sum(len(p[2]) for p in parts); res=dict(title=title,n=len({p[0] for p in parts}),since=str(days[0]),until=str(days[-1]),rules={})
    print(f"\n=== {title}: {res['n']} instruments, {N} days of them, {days[0]}..{days[-1]}, left out {bad} rows, chance {np.mean(np.concatenate([p[5] for p in parts]))*.1+.5:.3f}")
    for k in S:
        a,b=G[k,False],G[k,True]; t=np.concatenate([trades(s,p[2]) for s,p in zip(S[k],parts)]); fl=sum((np.diff(s)!=0).sum() for s in S[k])/N*yrs
        q=dict(ls=an(a),ls_sharpe=sh(a),ls_dd=stats(a)["dd"],lo=an(b),lo_sharpe=sh(b),lo_dd=stats(b)["dd"],flips=fl,win=float((t[:,0]>0).mean()),swin=float((t[t[:,1]<0,0]>0).mean()) if (t[:,1]<0).any() else None,
               luck_hold=luck(a-G["hold",False]) if k!="hold" else None,luck_plain=luck(a-G["plain",False]) if k not in("hold","plain") else None)
        res["rules"][k]=q; print(f"{k:8} L/S {q['ls']:7.1%} {q['ls_sharpe']:5.2f} dd {q['ls_dd']:4.0%} | L/flat {q['lo']:6.1%} {q['lo_sharpe']:5.2f} dd {q['lo_dd']:4.0%} | {fl:4.0f}/y won {q['win']:.0%} short won {q['swin'] or 0:.0%} | luck vs hold {q['luck_hold'] or 0:.3f} plain {q['luck_plain'] or 0:.3f}")
    rng=np.random.default_rng(7); real=res["rules"]["guard"]["ls_sharpe"]; sims=[]
    for _ in range(200):
        gs=[]
        for p in parts:
            m=len(p[2]); o=np.concatenate([np.arange(i,min(i+20,m)) for i in rng.permutation(np.arange(0,m,20))]); gs.append(pnl(fast(p[2],p[3],p[4],p[5][o]),p[2],p[9]))
        sims.append(sh(avg(gs)))
    res["shuffled_as_good"]=float(np.mean(np.array(sims)>=real)); print(f"shuffled as good: {res['shuffled_as_good']:.2f} (real {real:.2f}, median {np.median(sims):.2f})")
    one=[]
    for x in sorted({p[0] for p in parts}):
        g,h=(np.concatenate([pnl(s,p[2],p[9]) for s,p in zip(S[k],parts) if p[0]==x]) for k in("guard","hold")); one.append((x,len(g),g.mean()*yrs,g.mean()/g.std()*sqrt(yrs),h.mean()/h.std()*sqrt(yrs)))
    res["one"]=one; print("guard beats always long (Sharpe) in",sum(o[3]>o[4] for o in one),"of",len(one),"| made money in",sum(o[2]>0 for o in one))
    if len(one)<25: print(" ".join(f"{o[0]}:{o[3]:.2f}/{o[4]:.2f}" for o in one))
    r=res["rules"]; res["passed"]=bool(r["guard"]["ls_sharpe"]>max(r["hold"]["ls_sharpe"],r["plain"]["ls_sharpe"]) and max(r["guard"]["luck_hold"],r["guard"]["luck_plain"])<.01)
    print("PASSED" if res["passed"] else "NOT PASSED"); json.dump(res,open(f"res_{title.replace(' ','_')}.json","w"))
if __name__=="__main__":
    i=[x for x in z["index_symbols"]]; us={"US30","US2000"}
    groups={"us":("index",sorted(us),"Other US indices"),"world":("index",[x for x in i if x not in us|{"USTEC","US500"}],"Indices outside the US"),"metals":("metals",["GOLD","SILVER"],"Metals"),"energy":("energy",["WTI","BRENT","XNGUSD"],"Energy"),"share":("share",list(z["share_symbols"]),"Nasdaq 100 shares")}
    group(*groups[sys.argv[1]])
