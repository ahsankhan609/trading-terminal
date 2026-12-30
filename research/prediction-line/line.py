"""The prediction line and its test, as in rules.md."""
import numpy as np
from math import erfc, sqrt
def guard(close, low, high, tilt, width=1.0):
    """Side after each close, and the line that each close was compared with (fixed the day before)."""
    n=len(close); line=np.full(n,np.nan); side=np.zeros(n,int); nxt=np.full(n,np.nan); flips=np.zeros(n,bool)
    s=1; cur=None
    for i in range(n):
        if cur is not None:
            line[i]=cur
            if (close[i]<cur) if s==1 else (close[i]>cur): s=-s; cur=None; flips[i]=True
        up=close[i]*np.exp(width*low[i]*(1+.5*tilt[i])); dn=close[i]*np.exp(width*high[i]*(1-.5*tilt[i]))
        new=up if s==1 else dn
        cur=new if cur is None else (max(cur,new) if s==1 else min(cur,new))
        side[i]=s; nxt[i]=cur
    return side,line,nxt,flips
def cross(close,nxt):
    """Side by a line that is not a ratchet; nxt[i] is known at close i and compared at i+1."""
    line=np.r_[np.nan,nxt[:-1]]; side=np.where(close>line,1,-1); side[np.isnan(line)]=1
    return side,line,nxt,np.r_[False,side[1:]!=side[:-1]]
def ema(x,n):
    a=2/(n+1); o=np.empty(len(x)); o[0]=x[0]
    for i in range(1,len(x)): o[i]=o[i-1]+a*(x[i]-o[i-1])
    return o
def sma(x,n):
    o=np.full(len(x),np.nan); c=np.cumsum(np.r_[0,x]); o[n-1:]=(c[n:]-c[:-n])/n; return o
def pnl(side,close,cost=1e-4,open_=None,flat=False):
    """Simple returns of each day after the first. side[i] is held from close i to close i+1."""
    p=np.where(flat&(side<0),0,side).astype(float); r=close[1:]/close[:-1]-1
    turn=np.abs(np.diff(np.r_[p[0],p]))[:-1]
    if open_ is None: g=p[:-1]*r
    else:
        prev=np.r_[p[0],p[:-2]]; night=open_[1:]/close[:-1]; day=close[1:]/open_[1:]
        g=(1+prev*(night-1))*(1+p[:-1]*(day-1))-1
    return g-cost*turn
def stats(g):
    e=np.cumprod(1+g); y=len(g)/252
    return dict(cagr=e[-1]**(1/y)-1,sharpe=g.mean()/g.std()*sqrt(252),dd=(e/np.maximum.accumulate(np.r_[1,e])[1:]-1).min())
def trades(side,close,only=0):
    at=np.r_[0,np.flatnonzero(np.diff(side))+1,len(side)-1]
    t=[(side[a]*(close[b]/close[a]-1),side[a],b-a) for a,b in zip(at,at[1:]) if b>a]
    return np.array([x for x in t if not only or x[1]==only])
def luck(d,lag=10):
    m=d.mean(); r=d-m; n=len(d); v=r@r/n
    for k in range(1,lag+1): v+=2*(1-k/(lag+1))*(r[k:]@r[:-k])/n
    return erfc(abs(m/sqrt(v/n))/sqrt(2))
