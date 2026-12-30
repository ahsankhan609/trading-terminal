"""The rules of rules.md. simulate() gives every trade of one share."""
import csv, json, pathlib
from collections import defaultdict
from typing import NamedTuple
from zoneinfo import ZoneInfo
import datetime as dt
import numpy as np
HERE=pathlib.Path(__file__).parent; NY=ZoneInfo('America/New_York'); FEE=2/250
class V(NamedTuple):
    key:str; name:str; tp:float=1.5; be:bool=True; entries:int=2; flat:bool=False; last:int=950; far:float=9e9; stop:str='mid'; rvol:float=0; mirror:bool=False; free:bool=False
VARIANTS=[V('yours','Your rules'),V('nobe','No move to breakeven',be=False),V('one','First entry only',entries=1),V('flat','Closed at the end of the day',flat=True),
 V('tp1','Target 1R',tp=1.0,be=False),V('tp2','Target 2R',tp=2),V('tp3','Target 3R',tp=3),V('noon','No entry after 12:00',last=715),V('near','No entry far from the box',far=.5),
 V('wide','Stop at the other side of the box',stop='far'),V('vol','Only high opening volume',rvol=1.5),V('mirror','Control: opposite direction',mirror=True),V('free','Your rules without any costs (not possible)',free=True)]
class T(NamedTuple):
    day:str; side:int; no:int; i:int; entry:float; stop:float; target:float; j:int; exit:float; why:str; r:float; nights:int; lev:float; hi:float; lo:float; good:int
def daily(ticker):
    """Official open, high, low and close of each day."""
    d={}
    for f in ('daily.csv','daily_ny.csv'):
        for line in open(HERE/f):
            if line.startswith(ticker+','):
                _,_,day,*p=line.strip().split(','); d[day]=tuple(map(float,p[:4]))
    return d
def load(sym,official):
    """Columns: ts,o,h,l,c,v,spread; minute of the New York day; list of (day, from, to). As if all splits had happened."""
    x=np.load(HERE/'px'/f'{sym}.npz')['x']; x=x[np.unique(x[:,0],return_index=True)[1]]
    # New York time without a call for each candle: the offset is the same within a UTC day at these hours
    u=(x[:,0]//86400).astype(int); off={k:dt.datetime.fromtimestamp(k*86400+57600,NY).utcoffset().total_seconds() for k in np.unique(u)}
    loc=x[:,0]+np.array([off[k] for k in u]); m=((loc%86400)//60).astype(int); keep=(m>=570)&(m<960)&(((loc//86400).astype(int)+3)%7<5)
    x,m,loc=x[keep],m[keep],loc[keep]; dd=(loc//86400).astype(int); cut=np.flatnonzero(np.diff(dd))+1
    days=[(str(dt.date(1970,1,1)+dt.timedelta(int(dd[a]))),a,b) for a,b in zip(np.r_[0,cut],np.r_[cut,len(dd)])]
    x=x.copy(); splits=0
    for day,a,b in days:
        if day in official:
            k=official[day][3]/x[b-1,4]
            if abs(np.log(k))>.15: x[a:b,1:5]*=k; x[a:b,6]*=k; splits+=1
    med=np.nanmedian(x[:,6]/x[:,4]); x[:,6]=np.where(np.isnan(x[:,6]),med*x[:,4],x[:,6])
    return x,m,days,splits
def yahoo(folder,sym,last):
    f=HERE/folder/f"{sym.split('.')[0]}.json"; d=defaultdict(list)
    if not f.exists(): return d
    a=json.load(open(f)); q=a['indicators']['quote'][0]
    for t,h,l in zip(a['timestamp'],q['high'],q['low']):
        z=dt.datetime.fromtimestamp(t,NY); k=z.hour*60+z.minute
        if h and l and 570<=k<last: d[str(z.date())].append((h,l))
    return d
def boxes(x,m,days,official,sym):
    """High, low, first candle after it, last, opening volume against usual, how good: 3 exact, 2 first hour, 1 day."""
    full=yahoo('yf',sym,600); hour=yahoo('yh',sym,571); out=[]; vols=[]; tol=.001
    for day,a,b in days:
        n=int((m[a:b]<600).sum())
        if n<5 or b-a<20: out.append(None); continue
        H=x[a:a+n,2].max(); L=x[a:a+n,3].min(); good=1
        if m[a]>570:
            if day in official:
                o,h,l,_=official[day]; H0,L0=max(H,o),min(L,o); w=int((m[a:b]<630).sum())
                if len(full[day])==6: H=max(k[0] for k in full[day]); L=min(k[1] for k in full[day]); good=3
                elif len(hour[day])==1:
                    (hh,hl),=hour[day]; good=2
                    H=hh if hh>x[a:a+w,2].max()*(1+tol) else H0; L=hl if hl<x[a:a+w,3].min()*(1-tol) else L0
                else:
                    H=h if h>x[a:b,2].max()*(1+tol) else H0; L=l if l<x[a:b,3].min()*(1-tol) else L0
        else: good=3
        v=x[a:a+n,5].sum(); usual=np.mean(vols[-14:]) if len(vols)>=14 else np.nan; vols.append(v)
        out.append((H,L,a+n,b,v/usual,good))
    return out
def play(x,i,side,stop,tp,be,end):
    """From the candle after i. Returns index, price, reason, entry, target."""
    o,h,l,c,sp=x[:,1],x[:,2],x[:,3],x[:,4],x[:,6]
    e=c[i]+(sp[i] if side>0 else 0); r=(e-stop)*side; t=e+side*tp*r; one=e+side*r; moved=False; j=i+1
    while j<end:
        k=min(j+400,end); a=0 if side>0 else sp[j:k]
        if side>0: bad=l[j:k]<=stop; good=h[j:k]>=t; first=h[j:k]>=one
        else: bad=h[j:k]+a>=stop; good=l[j:k]+a<=t; first=l[j:k]+a<=one
        hit=bad|good
        if be and not moved: hit=hit|first
        if not hit.any(): j=k; continue
        q=int(hit.argmax()); z=j+q; add=0 if side>0 else sp[z]
        if bad[q]: return z,(min if side>0 else max)(o[z]+add,stop),'be' if moved else 'sl',e,t
        if good[q]: return z,(max if side>0 else min)(o[z]+add,t),'tp',e,t
        stop=e; moved=True
        if (c[z]+add-e)*side<=0: return z,e,'be',e,t
        j=z+1
    return end-1,c[end-1]+(0 if side>0 else sp[end-1]),'end',e,t
def simulate(x,m,days,bx,v,nightly=None,tday=None):
    """nightly: cost of a night as a part of the price, for a buy and a sell. tday: the trading day of each candle."""
    buy,sell=nightly or (.0598/360,-.0098/360)
    out=[]; ords=[dt.date.fromisoformat(d).toordinal() for d,_,_ in days]; idx=np.zeros(len(x),int)
    for q,(_,a,b) in enumerate(days): idx[a:b]=q
    for q,((day,a,b),box) in enumerate(zip(days,bx)):
        if not box: continue
        H,L,s,_,rv,good=box; R=H-L
        if R<=0 or (v.rvol and not rv>=v.rvol): continue
        cl=x[a:b,4]; n=0; ready=True; won=9**9
        for i in range(s,b-1):
            c=x[i,4]; side=1 if c>H else -1 if c<L else 0
            if not side: ready=True; continue
            if n and side!=last: ready=True
            if not ready: continue
            if m[i]>v.last or n>=v.entries or i>=won: break
            last=side; ready=False; n+=1
            if (c-H if side>0 else L-c)>v.far*R: continue
            stop=(H+L)/2 if v.stop=='mid' else (L if side>0 else H); z=side
            if v.mirror: z=-side; stop=c+(c-stop)
            j,px,why,e,t=play(x,i,z,stop,v.tp,v.be,b if v.flat else len(x)); r=(e-stop)*z
            if why=='tp' and n==1: won=j
            nights=int(tday[j]-tday[i]) if tday is not None else ords[idx[j]]-ords[q]
            cost=0 if v.free else FEE+nights*(buy if z>0 else sell)*e/r
            if why=='end' and not v.flat: why='open'
            out.append(T(day,z,n,i,e,stop,t,j,px,why,(px-e)*z/r-cost,nights,e/r,H,L,good))
    return out
def kind(t):
    if t.why=='open': return 'open'
    if t.why=='be' and t.r>-.25: return 'be'
    return 'win' if t.r>0 else 'loss'
