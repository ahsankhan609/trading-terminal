"""The same trades under the exit of the app: a half closed at 1R, and from 1.5R a stop that follows the price. Writes its figures into the app.

python half.py: needs out/, out5/ and sessions_out/ of the older tests, for the entries. An entry does not depend on the exit,
except that a second one needs that the first did not reach its target, and that did not change.
"""
import json,pickle,re
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime,timezone
from engine import *
from macro_terminal.orb import Bar,ORB_ASIA,ORB_LONDON,ORB_NEW_YORK,Signal,State,WON,follow,session
from macro_terminal.paper import nights_between
import markets
APP=HERE/'../../backend/macro_terminal/orb_backtest.json'; FEE3=1/250
at=lambda t:datetime.fromtimestamp(int(t),timezone.utc)
def prices(sym,file='markets.csv'):
    """What markets.prepare gives, but it reads only the lines of this market."""
    with open(HERE/file) as f: x=np.array([[float(v or 'nan') for v in l.strip().split(',')[2:9]] for l in f if l.startswith(f'{sym},5m,')])
    x=x[np.argsort(x[:,0])]; sp=np.where(x[:,6]>0,x[:,6],np.nan); x[:,6]=np.where(np.isnan(sp),np.nanmedian(sp/x[:,4])*x[:,4],sp); return x
def again(x,q,buy,sell,rules):
    """One trade of an older test under the rule of the app: result, R after costs, R before, old R."""
    s=Signal(q.no,q.side,at(x[q.i,0]+300),q.entry,q.stop,q.target,q.hi,q.lo,x[q.i,6]); bar=lambda r:Bar(at(r[0]),*r[1:5],r[6])
    ends=session(dt.date.fromisoformat(q.day),rules)[1]
    e=follow(s,(bar(r) for r in x[q.i+1:]),State(),ends,[bar(r) for r in x[max(0,q.i-14):q.i+1]])
    if e.result is None: return None
    end=nights_between(s.at,e.closed_at); mid=nights_between(s.at,e.moved_at) if e.moved_at else end
    nights=mid+(end-mid)/2; r=abs(q.entry-q.stop)
    return e.result,e.r-FEE3*(3 if e.moved_at else 2)-nights*(buy if q.side>0 else sell)*q.entry/r,e.r,q.r
def one(sym):
    f=next(iter((HERE/'out').glob(f'{sym}.*pkl')),None)
    if f: ticker=f.stem; x=load(ticker,daily(sym))[0]; cost=(.0598/360,-.0098/360)
    else: f=HERE/'out5'/f'{sym}.pkl'; x=prices(sym); cost=markets.NIGHT[sym]
    d=pickle.load(open(f,'rb'))
    return sym,d['first'],{k:[a for t in d['trades']['yours'] if t.side==k and (a:=again(x,t,*cost,ORB_NEW_YORK))] for k in (1,-1)}
def session_of(sym,rules,name):
    """Asia and London, from the older test of three sessions with any number of entries."""
    from sessions import T as _  # the pickle needs it
    ts=[t for t in pickle.load(open(HERE/'sessions_out'/f'free_{sym}_5.pkl','rb'))['f:tp1.5'] if t.ses==name and t.why!='open']
    x=prices(sym,'sessions.csv'); index={int(t):n for n,t in enumerate(x[:,0])}; got={1:[],-1:[]}
    for t in ts:
        e=t.entry; q=globals()['T'](t.day,t.side,t.no,index[t.ts-300],e,t.stop,e+1.5*(e-t.stop),0,t.exit,t.why,t.r,0,0,t.hi,t.lo,3)
        if z:=again(x,q,*markets.NIGHT[sym],rules): got[t.side].append(z)
    return min(t.day for t in ts),got
def side(q):
    c=Counter(a[0] for a in q); return dict(wins=sum(c[w] for w in WON),halves=c['half'],losses=c['loss'],r=round(float(sum(a[1] for a in q)),2))
def line(name,q):
    n=len(q); c=Counter(a[0] for a in q); won=sum(c[w] for w in WON); a=np.array([z[1:] for z in q]); m=a.mean(0); d=a[:,0]-a[:,2]
    old=c['win']; print(f"{name:16s}{n:7d} won {won/(won+c['loss']):6.1%} (1.5R {c['win']/n:5.1%}, only 1R {c['half']/n:5.1%}) old {old/(old+c['loss']):6.1%} | new {m[0]:+.3f}R  old {m[2]:+.3f}R  without costs {m[1]:+.3f}R | difference {d.mean():+.4f} +- {d.std()/n**.5:.4f}")
if __name__=='__main__':
    known=json.loads(APP.read_text(encoding='utf-8'))
    # The shares of the Nasdaq 100 that came later, as far as they were tested.
    added=re.findall(r"\('(\w+)', '\w+\.NAS-24'",(APP.parent/'migrations/0043_nasdaq_100_shares.sql').read_text(encoding='utf-8'))
    added=[s for s in added if any((HERE/'out').glob(f'{s}.*pkl'))]
    first=[s for s in known['new-york'] if s not in added]
    with ProcessPoolExecutor(5) as p:
        R=list(p.map(one,first+added))
        AS=session_of('GOLD',ORB_ASIA,'Asia'); LO=dict(zip(ORB_LONDON.symbols,p.map(session_of,ORB_LONDON.symbols,[ORB_LONDON]*6,['London']*6)))
    entry=lambda f,q:{'since':f,'buy':side(q[1]),'sell':side(q[-1])}; new={s:entry(f,q) for s,f,q in R}
    allof=lambda names:[a for s,_,q in R if s in names for k in (1,-1) for a in q[k]]
    for s in markets.NAMES: line(s,allof([s]))
    line('six markets',allof(markets.NAMES)); line('35 shares',allof(set(first)-set(markets.NAMES))); line(f'{len(added)} of US100',allof(added)); line('all shares',allof(set(new)-set(markets.NAMES))); gold=AS[1]; line('gold in Asia',gold[1]+gold[-1])
    for s,(f,q) in LO.items(): line(f'{s} London',q[1]+q[-1])
    line('London, all',[a for f,q in LO.values() for k in (1,-1) for a in q[k]])
    j=lambda k,v:f'  {json.dumps(k)}: {json.dumps(v)}'
    parts={'asia':{'GOLD':entry(*AS)},'london':{s:entry(*v) for s,v in LO.items()},'new-york':new}
    APP.write_text('{\n'+',\n'.join(f' {json.dumps(n)}: {{\n'+',\n'.join(j(k,v) for k,v in d.items())+'\n }' for n,d in parts.items())+'\n}\n',encoding='utf-8',newline='\n')
