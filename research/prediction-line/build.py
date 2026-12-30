import json, sys, numpy as np
from pathlib import Path
from line import *
z=np.load("dump.npz"); D={}
R=lambda a,n=2:[None if np.isnan(x) else round(float(x),n) for x in a]
for sym in ("USTEC","US500"):
    q=np.load(f"line_{sym}.npz"); at,lo,hi,tilt,ch=(q[k] for k in("at","lo","hi","tilt","ch")); full=z[sym+"_close"]
    o,h,l,c=(z[f"{sym}_{k}"][at] for k in("open","high","low","close")); e=ema(full,20)[at]; n=len(c)
    mv=np.diff(np.log(full)); sd=np.array([mv[max(0,i-60):i].std() for i in at])*sqrt(3)*1.2816; zero=0*tilt
    g=guard(c,lo,hi,tilt); b=cross(c,e*np.exp(-tilt*(hi-lo)/2)); one=np.ones(n,int)
    rules=[("guard","Guard line",g),("balance","Balance line",b),("plain","Guard line without any model",guard(c,-sd,sd,zero)),("ema","EMA 20",cross(c,e)),("sma","SMA 200",cross(c,sma(full,200)[at])),("hold","Always long",(one,None,None,np.zeros(n)))]
    T=[]
    for i,name,r in rules:
        a,f=(stats(pnl(r[0],c,flat=x)) for x in(False,True)); t=trades(r[0],c)
        T.append(dict(id=i,name=name,a=list(a.values()),b=list(f.values()),n=float(r[3].sum()/n*252),win=None if i=="hold" else float((t[:,0]>0).mean())))
    day=[str(d) for d in q["day"]]
    D[sym]=dict(day=day,next=str(np.busday_offset(day[-1],1)),o=R(o),h=R(h),l=R(l),c=R(c),ema=R(e),chance=R(ch,4),models=[R(m,4) for m in q["chance"].mean(1)],
      guard=dict(side=g[0].tolist(),line=R(g[1]),next=round(float(g[2][-1]),2)),balance=dict(side=b[0].tolist(),line=R(b[1]),next=round(float(b[2][-1]),2)),table=T,today="")
D|=json.loads(Path("words.json").read_text(encoding="utf-8"))
lib=Path(str(Path(__file__).resolve().parents[2] / "app/node_modules/lightweight-charts/dist/lightweight-charts.standalone.production.js")).read_text(encoding="utf-8")
p=Path("page.html").read_text(encoding="utf-8").replace("/*LIB*/",lib.replace("</script","<\\/script")).replace("/*DATA*/",json.dumps(D,separators=(",",":")).replace("</","<\\/"))
Path(sys.argv[1]).write_text(p,encoding="utf-8"); print(len(p))
