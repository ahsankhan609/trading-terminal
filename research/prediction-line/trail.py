import numpy as np
from line import *
z=np.load("dump.npz")
for x in("USTEC","US500"):
    q=np.load(f"line_{x}.npz"); at=q["at"]; o,h,l,c=(z[f"{x}_{k}"][at] for k in("open","high","low","close")); d=q["day"]; n=len(c)
    s,line,nxt,f=guard(c,q["lo"],q["hi"],q["tilt"])
    out={"close":[],"stop":[]}; be=[]; 
    for i in np.flatnonzero(f&(s==1)):
        j=i+1
        while j<n and s[j]==1: j+=1
        if j<n: out["close"].append((c[j]/c[i]-1-2e-4,j-i))
        k=i+1
        while k<n and l[k]>line[k]: k+=1
        if k<n: out["stop"].append((min(o[k],line[k])/c[i]-1-2e-4,k-i))
        end=min(j,n); w=[t-i for t in range(i,end) if nxt[t]>c[i]]; be.append(w[0] if w else None)
    print("\n",x,"buys",len(be),"stop got above entry before the exit:",f"{np.mean([b is not None for b in be]):.0%}","typical days until then",np.median([b for b in be if b is not None]))
    for k,v in out.items():
        r=np.array(v); g=r[:,0]; win=g>0; e=np.cumprod(1+g); print(f"{k:6} n {len(g)} won {win.mean():.0%} avg {g.mean():+.2%} avg win {g[win].mean():+.2%} avg loss {g[~win].mean():+.2%} worst {g.min():+.1%} best {g.max():+.1%} days {np.median(r[:,1]):.0f} | per year {e[-1]**(1/14)-1:.1%} days in market {r[:,1].sum()/n:.0%} | since 2024 won",end=" ")
        r2=[t[0] for t,i in zip(v,np.flatnonzero(f&(s==1))) if d[i]>=np.datetime64("2024-01-01")]; print(f"{np.mean(np.array(r2)>0):.0%} of {len(r2)} avg {np.mean(r2):+.2%}")
    i=np.flatnonzero(f&(s==1))[-1]; print("last buy",d[i],round(c[i],1),"day low/lines since",[(str(d[k])[5:],round(l[k],1),round(line[k],1)) for k in range(i+1,n)],"next",round(nxt[-1],1),f"locked {nxt[-1]/c[i]-1:+.2%} open {c[-1]/c[i]-1:+.2%}")
    i=np.flatnonzero(f&(s==1)); print("last 10 buys",[(str(d[a])[2:],f"{out['close'][m][0]:+.1%}") for m,a in list(enumerate(i))[-11:-1]])
# exploration on all indices
import markets as M
W,lo3,hi3=M.walk("index"); Z=M.z; names=list(Z["index_symbols"]); R=[]
for x in names:
    r=np.flatnonzero((Z["index_symbol"]==names.index(x))&(Z["index_day"]>=np.datetime64("2013-01-01"))); C=Z[f"index/{x}/close"]; at=np.searchsorted(Z[f"index/{x}/day"],Z["index_day"][r]); c=C[at]; ch=W[r].mean((1,2)); s=M.fast(c,lo3[r].mean(1),hi3[r].mean(1),np.clip((ch-.5)/.1,-1,1)); m2=sma(C,200)[at]
    fl=np.r_[0,np.flatnonzero(np.diff(s))+1,len(s)-1]
    for a,b in zip(fl,fl[1:]):
        if s[a]==1 and a>0 and b<len(s)-1: R.append((c[b]/c[a]-1-4e-4,ch[a],c[a]>m2[a],Z["index_day"][r][a].astype("datetime64[M]").astype(int),b-a,names.index(x)))
R=np.array(R); g=R[:,0]
def diff(m): # months as clusters, because the indices move together
    a,b=g[m].mean(),g[~m].mean(); mo=np.unique(R[:,3]); rng=np.random.default_rng(1); idx={k:np.flatnonzero(R[:,3]==k) for k in mo}; bs=[]
    for _ in range(2000):
        i=np.concatenate([idx[k] for k in rng.choice(mo,len(mo))]); bs.append(g[i][m[i]].mean()-g[i][~m[i]].mean())
    return a,b,(g[m]>0).mean(),(g[~m]>0).mean(),np.quantile(bs,[.025,.975])
print("\nall buys",len(g),f"won {(g>0).mean():.0%} avg {g.mean():+.2%}")
q=np.quantile(R[:,1],[1/3,2/3]); print("chance thirds",q.round(3),[f"{(g[k]>0).mean():.0%} {g[k].mean():+.2%}" for k in(R[:,1]<q[0],(R[:,1]>=q[0])&(R[:,1]<q[1]),R[:,1]>=q[1])])
for t,m in(("chance above median",R[:,1]>np.median(R[:,1])),("above SMA200",R[:,2]>0)): a=diff(m); print(t,f"yes {a[0]:+.2%} won {a[2]:.0%}, no {a[1]:+.2%} won {a[3]:.0%}, difference 95% {a[4][0]:+.2%} to {a[4][1]:+.2%}")
