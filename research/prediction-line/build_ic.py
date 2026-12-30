"""The page on the prices of IC Markets. The older one is prototype_yahoo.html (build.py)."""
import json, sys, numpy as np
from pathlib import Path
from line import *
OUT,START=sys.argv[1],60
Z=np.load("ic.npz"); I=np.load("dump.npz"); M=np.load("dump2.npz"); W=np.stack([np.load(f"walk_ic{h}.npz")["out"] for h in(1,2,3)],1); names=list(Z["symbols"])
Wo=[(np.load(f"w2_metals_{h}_logistic.npz"),{y:np.load(f"w2_metals_{h}_{y}.npz") for y in range(2013,2027)}) for h in(1,2,3)]
def old_metal(x):
    """Chances (row, horizon, model) and 3-day edges on MetaQuotes, 2013 on."""
    d=M["metals_day"]; n=len(d); C=np.full((n,3,3),np.nan); lo=np.full((n,3),np.nan); hi=lo.copy()
    for h,(L,Y) in enumerate(Wo):
        C[:,h,0]=L["chance"]
        if h==2: lo[:,0],hi[:,0]=L["low"],L["high"]
        for y,q in Y.items():
            now=d.astype("datetime64[Y]")==np.datetime64(str(y))
            for m,k in((1,"both"),(2,"trees")):
                C[now,h,m]=q[k+"_chance"]
                if h==2: lo[now,m],hi[now,m]=q[k+"_low"],q[k+"_high"]
    r=np.flatnonzero((M["metals_symbol"]==list(M["metals_symbols"]).index(x))&(d>=np.datetime64("2013-01-01"))); return d[r],C[r].mean(1),lo[r].mean(1),hi[r].mean(1)
def buys(c,s,f,cost):
    b=[i for i in np.flatnonzero(f&(s==1))]; x=np.flatnonzero(f&(s==-1)); return np.array([c[x[x>i][0]]/c[i]-1-cost for i in b if (x>i).any()])
tl=lambda ch:np.clip((ch-.5)/.1,-1,1)
def rec(g): return dict(n=len(g),won=float((g>0).mean()),win=float(g[g>0].mean()),loss=float(g[g<=0].mean()),avg=float(g.mean()))
R=lambda a,n=2:[None if np.isnan(v) else round(float(v),n) for v in a]
D={}
for x,title,src,cost,dp in(("US100","US100 (NQ)","USTEC",2e-4,1),("US500","US500 (ES)","US500",2e-4,1),("GOLD","Gold","GOLD",4e-4,2),("SILVER","Silver","SILVER",1e-3,3)):
    day=Z[x+"_day"]; o,h,l,c=Z[x].T
    if x[:2]=="US":
        q=np.load(f"line_{src}.npz"); pd,pc,plo,phi=q["day"],q["chance"].mean(1),q["lo"],q["hi"]; oc=I[src+"_close"][q["at"]]; os,_,_,of=guard(oc,plo,phi,q["tilt"]); od,where=pd,"Yahoo"
    else:
        pd,pc,plo,phi=old_metal(x); oc=M[f"metals/{x}/close"][np.searchsorted(M[f"metals/{x}/day"],pd)]; od=pd; os,_,_,of=guard(oc,plo,phi,tl(pc.mean(1))); where="MetaQuotes"
        r=np.flatnonzero((Z["symbol"]==names.index(x))&Z["counts"]&(Z["day"]>=np.datetime64("2024-03-19"))); k=pd<np.datetime64("2024-03-19")
        pd,pc,plo,phi=np.r_[pd[k],Z["day"][r]],np.r_[pc[k],W[r][...,0].mean(1)],np.r_[plo[k],W[r][:,2,:,1].mean(1)],np.r_[phi[k],W[r][:,2,:,2].mean(1)]
    long=rec(buys(oc,os,of,cost)); assert (np.diff(pd)>np.timedelta64(0,"D")).all()
    at=np.searchsorted(pd,day,side="right")-1; late=(day-pd[at]).astype(int); same=late==0
    m,lo,hi=pc[at],plo[at],phi[at]; ch=m.mean(1); t=tl(ch); e=ema(c,20); mv=np.diff(np.log(c)); sd=np.array([mv[max(0,i-60):i].std() if i>1 else np.nan for i in range(len(c))])*sqrt(3)*1.2816
    v=slice(START,None); day,o,h,l,c,m,lo,hi,ch,t,e,sd=(a[v] for a in(day,o,h,l,c,m,lo,hi,ch,t,e,sd)); n=len(c)
    g=guard(c,lo,hi,t); b=cross(c,e*np.exp(-t*(hi-lo)/2)); one=np.ones(n,int); T=[]
    for i,name,r in(("guard","Guard line",g),("balance","Balance line",b),("plain","Guard line without any model",guard(c,-sd,sd,0*t)),("ema","EMA 20",cross(c,e)),("hold","Always long",(one,None,None,np.zeros(n)))):
        a,f=(stats(pnl(r[0],c,cost/2,flat=k)) for k in(False,True)); tr=trades(r[0],c); T.append(dict(id=i,name=name,a=list(a.values()),b=list(f.values()),n=float(r[3].sum()/n*252),win=None if i=="hold" else float((tr[:,0]>0).mean())))
    now=rec(buys(c,g[0],g[3],cost)); ds=[str(d) for d in day]
    # how often both sources are on the same side, from where both have settled
    j=np.isin(od,day)&(od>=day[20]); k=np.searchsorted(day,od[j]); agree=float((os[j]==g[0][k]).mean())
    print(x,ds[0],ds[-1],n,f"days without a prediction {(~same[v]).sum()}, oldest used {late[v].max()} days | IC {now} | longer {long} | same side {agree:.0%} | side {g[0][-1]} close {c[-1]} next {g[2][-1]:.3f} balance next {b[2][-1]:.3f}")
    D[x]=dict(title=title,dp=dp,cost=cost,where=where,since=str(od[0])[:4],long=long,agree=agree,day=ds,next=str(np.busday_offset(ds[-1],1)),o=R(o,4),h=R(h,4),l=R(l,4),c=R(c,4),ema=R(e,4),chance=R(ch,4),models=[R(q,4) for q in m],asof=str(pd[at[-1]]),
      guard=dict(side=g[0].tolist(),line=R(g[1],4),next=round(float(g[2][-1]),4)),balance=dict(side=b[0].tolist(),line=R(b[1],4),next=round(float(b[2][-1]),4)),table=T)
P={"D":D,**json.loads(Path("words_ic.json").read_text(encoding="utf-8"))}; D=P.pop("D")|P
lib=Path(str(Path(__file__).resolve().parents[2] / "app/node_modules/lightweight-charts/dist/lightweight-charts.standalone.production.js")).read_text(encoding="utf-8")
p=Path("page_ic.html").read_text(encoding="utf-8").replace("/*LIB*/",lib.replace("</script","<\\/script")).replace("/*DATA*/",json.dumps(D,separators=(",",":")).replace("</","<\\/")); Path(OUT).write_text(p,encoding="utf-8")
