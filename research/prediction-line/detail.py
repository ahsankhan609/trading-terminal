from markets import *
for kind in("metals","energy","index"):
    W,lo3,hi3=walk(kind); names=list(z[kind+"_symbols"])
    for x in names:
        r=np.flatnonzero((z[kind+"_symbol"]==names.index(x))&(z[kind+"_day"]>=np.datetime64("2013-01-01"))); d=z[kind+"_day"][r]
        C=z[f"{kind}/{x}/close"]; at=np.searchsorted(z[f"{kind}/{x}/day"],d); c=C[at]; T=np.clip((W[r].mean((1,2))-.5)/.1,-1,1); k=COST.get(x,BASE[kind])
        s=fast(c,lo3[r].mean(1),hi3[r].mean(1),T); g,f,h=pnl(s,c,k),pnl(s,c,k,flat=True),pnl(np.ones(len(c),int),c,k); y=d.astype("datetime64[Y]").astype(int)[1:]+1970; Y=(d[-1]-d[0]).astype(int)/365.25
        a=lambda q:np.prod(1+q)**(1/Y)-1; t=trades(s,c)
        print(f"{x:8} L/S {a(g):6.1%} dd {stats(g)['dd']:4.0%} | long only {a(f):6.1%} dd {stats(f)['dd']:4.0%} | hold {a(h):6.1%} dd {stats(h)['dd']:4.0%} | won {(t[:,0]>0).mean():.0%} luck {luck(g-h):.2f}")
        if kind=="metals":
            print("  year guard/hold:"," ".join(f"{i%100}:{np.prod(1+g[y==i])-1:+.0%}/{np.prod(1+h[y==i])-1:+.0%}" for i in range(2013,2027)))
            print("  without its best year:",*(f"{n} {np.prod(1+q[y!=b])**(1/(Y-1))-1:.1%}" for n,q,b in[("guard",g,max(range(2013,2027),key=lambda i:g[y==i].sum()))]))
