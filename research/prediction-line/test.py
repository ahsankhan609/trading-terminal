import json, numpy as np
from line import *
z=np.load("dump.npz"); W=np.stack([np.load(f"walk{h}.npz")["out"] for h in (1,2,3)],1) # row,h,model,(chance,low,high)
names=list(z["symbols"]); save={}
st={(a,b,int(c),int(d)):(e,f,g) for a,b,(c,d,e,f,g),l in zip(z["st_symbol"],z["st_day"].astype(str),z["st"],z["st_live"]) if not l}
for sym in ("USTEC","US500"):
    rows=np.flatnonzero((z["symbol"]==names.index(sym))&(z["day"]>=np.datetime64("2013-01-01")))
    rows=rows[np.argsort(z["day"][rows])]; w=W[rows]; day=z["day"][rows]
    P=z[sym+"_day"]; at=np.searchsorted(P,day); assert (P[at]==day).all()
    close,op=z[sym+"_close"][at],z[sym+"_open"][at]; full=z[sym+"_close"]
    diff=[abs(w[i,h-1,m-1]-np.array(st[sym,str(d),h,m])).max() for i,d in enumerate(day) for h in(1,2,3) for m in(1,2,3) if (sym,str(d),h,m) in st]
    print(f"\n=== {sym} {day[0]}..{day[-1]} {len(day)} days; matches stored: n={len(diff)} max diff {max(diff):.2g}; nan {np.isnan(w).sum()}; gaps {len(P)-at[0]-len(day)}")
    ch=w[...,0].mean((1,2)); lo=w[:,2,:,1].mean(1); hi=w[:,2,:,2].mean(1); tilt=np.clip((ch-.5)/.1,-1,1)
    mv=np.log(full[1:]/full[:-1]); sd=np.array([mv[max(0,i-60):i].std() for i in at])*sqrt(3)*1.2816
    e=lambda n:ema(full,n)[at]; half=(hi-lo)/2; zero=0*tilt
    print(f"chance mean {ch.mean():.3f} 5-95% {np.quantile(ch,.05):.3f}-{np.quantile(ch,.95):.3f}; below 50%: {(ch<.5).mean():.1%}; range {lo.mean():.4f} {hi.mean():.4f}")
    R={"always long":(np.ones(len(day),int),)*1+(None,None,np.zeros(len(day),bool)),
       "GUARD":guard(close,lo,hi,tilt),"BALANCE":cross(close,e(20)*np.exp(-tilt*half)),
       "guard no tilt":guard(close,lo,hi,zero),"guard plain vol":guard(close,-sd,sd,zero),
       "EMA20":cross(close,e(20)),"SMA50":cross(close,sma(full,50)[at]),"SMA200":cross(close,sma(full,200)[at])}
    base=pnl(R["always long"][0],close); plain=pnl(R["guard plain vol"][0],close)
    print(f"{'':16}{'cagr':>7}{'shrp':>6}{'maxdd':>7}{'flip/y':>7}{'win':>5} {'L win':>5}{'L avg':>7}{'S win':>6}{'S avg':>7} | flat: {'cagr':>5}{'shrp':>6}{'maxdd':>7} | open {'cagr':>5} | luck vs long, vs plain")
    for k,r in R.items():
        s=r[0]; g=pnl(s,close); f=pnl(s,close,flat=True); o=stats(pnl(s,close,open_=op)); a,b=stats(g),stats(f)
        t=trades(s,close); L=t[t[:,1]>0]; S=t[t[:,1]<0]
        sh=(f"{(S[:,0]>0).mean():6.0%}{S[:,0].mean():7.2%}" if len(S) else " "*13)
        print(f"{k:16}{a['cagr']:7.1%}{a['sharpe']:6.2f}{a['dd']:7.0%}{r[3].sum()/len(s)*252:7.1f}{(t[:,0]>0).mean():5.0%} {(L[:,0]>0).mean():5.0%}{L[:,0].mean():7.2%}{sh} |      {b['cagr']:6.1%}{b['sharpe']:6.2f}{b['dd']:7.0%} |     {o['cagr']:6.1%} | {luck(g-base) if k!='always long' else 1:.2f} {luck(g-plain) if k!='guard plain vol' and k!='always long' else 1:.2f}")
    print("width:"," ".join(f"{x}x {stats(pnl(q[0],close))['sharpe']:.2f}/{stats(pnl(q[0],close,flat=True))['sharpe']:.2f} ({q[3].sum()/len(day)*252:.0f}/y)" for x in(.5,1,1.5,2,3) for q in[guard(close,lo,hi,tilt,x)]))
    rng=np.random.default_rng(7); n=len(day); real=stats(pnl(R["GUARD"][0],close))["sharpe"]; sims=[]
    for _ in range(1000):
        b=rng.permutation(np.arange(0,n,20)); ix=np.concatenate([np.arange(i,min(i+20,n)) for i in b]); sims.append(stats(pnl(guard(close,lo,hi,tilt[ix])[0],close))["sharpe"])
    print(f"tilt shuffled: real {real:.2f}, shuffled median {np.median(sims):.2f}, share of shuffles as good {np.mean(np.array(sims)>=real):.2f}")
    yr=day.astype("datetime64[Y]").astype(int)[1:]+1970
    for k in("always long","GUARD","BALANCE"):
        g=pnl(R[k][0],close); print(f"{k:12}"," ".join(f"{y%100}:{np.prod(1+g[yr==y])-1:+.0%}" for y in range(2013,2027)))
    np.savez(f"line_{sym}.npz",day=day,at=at,chance=w[...,0],lo=lo,hi=hi,ch=ch,tilt=tilt)
