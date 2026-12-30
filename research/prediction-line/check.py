import numpy as np
from line import *
r=np.random.default_rng(1);n=2000;c=100*np.exp(np.cumsum(r.normal(0,.01,n)));lo=-r.uniform(.01,.03,n);hi=r.uniform(.01,.03,n);t=r.uniform(-1,1,n)
s,l,x,f=guard(c,lo,hi,t)
b=np.r_[1,s[:-1]]
assert np.allclose(l[1:],x[:-1])                                   # compared level was fixed the day before
assert all((s[i]==1)==(c[i]>=l[i]) or c[i]==l[i] for i in range(1,n)) # side == which side of the line it closed on
assert (x[s==1]<c[s==1]).all() and (x[s==-1]>c[s==-1]).all()        # under in longs, over in shorts
for i in range(1,n):
    if not f[i] and b[i]==1: assert x[i]>=x[i-1]
    if not f[i] and b[i]==-1: assert x[i]<=x[i-1]
for k in (300,999,1500):                                          # cutting off the future changes nothing
    q=guard(c[:k],lo[:k],hi[:k],t[:k]); assert (q[0]==s[:k]).all() and np.allclose(q[2],x[:k])
    q=cross(c[:k],ema(c[:k],20)); assert (q[0]==cross(c,ema(c,20))[0][:k]).all()
assert np.isclose(np.prod(1+pnl(np.ones(n,int),c,0)),c[-1]/c[0]); assert np.allclose(pnl(s,c,0),pnl(s,c,0,open_=np.r_[c[0],c[:-1]]))
print("all checks passed, flips",f.sum())
