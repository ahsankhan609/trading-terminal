"""The backtest that the app shows. Entries and exits both come from the code of the app (orb.py), so they cannot differ from the live rules.

python backtest.py: every instrument and session, writes ../../backend/macro_terminal/orb_backtest.json
python backtest.py --look: only prints. --nights: also what the live symbols would do with their nights
Run it again after every change of orb.py. The prices are those of load.py, yf.py and yf2.py, and sessions.csv.

IC Markets has no candle of a share at 09:30 and at 15:55, except in the symbols that trade around the clock, which begin in
April 2026 or later. Both are put back here: the first from the box of engine.boxes() and the official opening, the last from the
official close. Without the last one, a trade could not begin at 15:50, and one that ran until the end of the session was only
closed on the next morning.

The app follows shares only in regular hours, so these candles are enough. A few shares exist only as a symbol that trades around the
clock: they are tested on the candles of load24.py, without their nights, for a much shorter time.
"""
import hashlib,json,sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from engine import *
import markets
from macro_terminal.orb import Bar,ORB_NEW_YORK,SESSIONS,STEP,State,WON,follow,session,signals_of
from macro_terminal.paper import nights_between
from macro_terminal.trading import ends_of,in_hours,is_split,trades_on
APP=HERE/'../../backend/macro_terminal/orb_backtest.json'; LAST=dt.date(2026,12,29); FEE1=1/250; SHARE=(.0598/360,-.0098/360)
at=lambda t:dt.datetime.fromtimestamp(int(t),dt.UTC)
bar=lambda r:Bar(at(r[0]),*map(float,r[1:5]),float(r[6]))
@cache
def official():
    """engine.daily() for all shares at once."""
    d=defaultdict(dict)
    for f in ('daily.csv','daily_ny.csv'):
        for l in open(HERE/f): s,_,day,*p=l.strip().split(','); d[s][day]=tuple(map(float,p[:4]))
    return d
def test(bars,days,rules,cost,splits=()):
    """All closed trades: day, number, side, result, R after costs. bars: in order. days: of the session, in its own calendar.
    splits: the first candles after a split of the share. Like in the app, a trade that is open then does not count."""
    ts=np.array([b.ts.timestamp() for b in bars]); out=[]; until=cache(ends_of(rules,share=cost==SHARE))
    for day in days:
        opens,ends=session(day,rules); a,b=(int(np.searchsorted(ts,t.timestamp())) for t in (opens,ends))
        for s in signals_of(day,bars[a:b],rules):
            i=int(np.searchsorted(ts,s.at.timestamp())); stop=next((n for n in splits if n>=i),len(bars)); e=follow(s,(bars[n] for n in range(i,stop)),State(),until,bars[max(0,i-15):i])
            if e.result is None: continue
            end=nights_between(s.at,e.closed_at); mid=nights_between(s.at,e.moved_at) if e.moved_at else end
            nights=(mid+end)/2; r=e.r-FEE1*(3 if e.moved_at else 2)-nights*cost[s.side<0]*s.entry/abs(s.entry-s.stop)
            out.append((day,s.number,s.side,e.result,r))
    return out
def whole(day,part,box,prices):
    """The candles of a share on one day, with the first and the last one."""
    opens,ends=session(day,ORB_NEW_YORK); o,_,_,c=prices or (part[0].open,0,0,part[-1].close); H,L=box[:2]; first,last=part[0],part[-1]
    if first.ts>opens:
        rest=[b for b in part if b.ts<opens+6*STEP]; o=min(max(o,L),H); near=o,first.open
        high=max(*near,H if H>max(b.high for b in rest) else L); low=min(*near,L if L<min(b.low for b in rest) else H)
        part=[Bar(opens,o,high,low,first.open,first.spread),*part]
    if last.ts<ends-STEP:
        c-=last.spread/2  # candles are prices to sell at
        if abs(c/last.close-1)>.03: c=last.close
        part=[*part,Bar(ends-STEP,last.close,max(last.close,c),min(last.close,c),c,last.spread)]
    return part
def share(sym):
    f=next((HERE/'px').glob(f'{sym}.*npz')); known=official()[sym]; x,m,days,_=load(f.stem,known); bars=[]; use=[]
    # Yahoo lowers all older prices when a part of a company becomes a company of its own (CMCSA). The candles have to follow.
    k=[known[d][3]/x[b-1,4] if d in known else np.nan for d,a,b in days]
    for n,(_,a,b) in enumerate(days):
        w=np.nanmedian(k[max(0,n-3):n+4]) if np.isfinite(k[max(0,n-3):n+4]).any() else 1
        if abs(w-1)>.02: x[np.ix_(range(a,b),(1,2,3,4,6))]*=w
    for (d,a,b),box in zip(days,boxes(x,m,days,known,f.stem)):
        day=dt.date.fromisoformat(d); part=[bar(r) for r in x[a:b]]
        if box and trades_on(day): use.append(day); part=whole(day,part,box,known.get(d))
        bars+=part
    return sym,{'new-york':(use[0],test(bars,use,ORB_NEW_YORK,SHARE))}
def live(sym,every=False):
    """A share on the symbol of the live signals. every: also with its nights, as the app did until 31 December 2026."""
    f=HERE/'px24'/f'{sym}.npz'
    if not f.exists(): return sym,None
    x=np.load(f)['x']; x=x[np.unique(x[:,0],return_index=True)[1]]; known=np.flatnonzero(np.isfinite(x[:,6]))
    x[:,6]=x[known[np.clip(np.searchsorted(known,np.arange(len(x)),'right')-1,0,None)],6]; bars=[b for b in map(bar,x) if every or in_hours(b.ts)]  # the spread before it
    d0=bars[0].ts.astimezone(NY).date()+dt.timedelta(1); days=[d for n in range((LAST-d0).days+1) if trades_on(d:=d0+dt.timedelta(n))]
    q=test(bars,days,ORB_NEW_YORK,SHARE,[n for n in range(1,len(bars)) if is_split(bars[n-1].close,bars[n].open)])
    return sym,{'new-york':(min(t[0] for t in q),q)} if q else None
def market(sym):
    with open(HERE/'sessions.csv') as f: x=np.array([[float(v or 'nan') for v in l.strip().split(',')[2:9]] for l in f if l.startswith(f'{sym},5m,')])
    x=x[np.argsort(x[:,0])]; sp=np.where(x[:,6]>0,x[:,6],np.nan); x[:,6]=np.where(np.isnan(sp),np.nanmedian(sp/x[:,4])*x[:,4],sp); bars=[bar(r) for r in x]; out={}
    for key,rules in SESSIONS.items():
        if rules.symbols and sym not in rules.symbols: continue
        d0,d1=(b.ts.astimezone(rules.zone).date() for b in (bars[0],bars[-1])); q=test(bars,[d for n in range((d1-d0).days+1) if trades_on(d:=d0+dt.timedelta(n),rules)],rules,markets.NIGHT[sym])
        out[key]=min(t[0] for t in q),q
    return sym,out
def side(q):
    c=Counter(t[3] for t in q); return dict(wins=sum(c[w] for w in WON),halves=c['half'],losses=c['loss'],r=round(sum(t[4] for t in q),2))
def line(name,q,old=()):
    c=Counter(t[3] for t in q); n=len(q); r=np.array([t[4] for t in q]); k=sum(o['wins']+o['losses'] for o in old)
    was=f" | before {k:6d} won {sum(o['wins'] for o in old)/k:5.1%} {sum(o['r'] for o in old)/k:+.3f}R" if k else ''
    print(f"{name:20s}{n:7d} won {(c['win']+c['half'])/n:5.1%} (1.5R {c['win']/n:5.1%}, only 1R {c['half']/n:5.1%}) {r.mean():+.3f}R +- {r.std()/n**.5:.3f}{was}")
if __name__=='__main__':
    old=json.loads(APP.read_text(encoding='utf-8'))
    listed=[l.split()[0] for l in open(HERE/'shares24.txt')]; long=[s for s in listed if any((HERE/'px').glob(f'{s}.*npz'))]
    with ProcessPoolExecutor(6) as p:
        a=p.map(market,markets.NAMES); b=p.map(share,long); c=p.map(live,listed); n=p.map(live,listed,[True]*len(listed)) if '--nights' in sys.argv else (); R=dict([*a,*b]); N={s:v for s,v in c if v}; W={s:v for s,v in n if v}
    R|={s:v for s,v in N.items() if s not in R}; order=[*markets.NAMES,*listed]
    new={key:{s:R[s][key] for s in order if key in R.get(s,())} for key in SESSIONS}
    for key,d in new.items():
        for part,want in (('six markets',True),('shares',False)):
            some=[s for s in d if (s in markets.NAMES)==want]
            if want: [line(f'{s} {key}',d[s][1],[old[key][s][k] for k in ('buy','sell') if s in old[key]]) for s in some]
            if some: line(f'{part} {key}',[t for s in some for t in d[s][1]],[old[key][s][k] for s in some if s in old[key] for k in ('buy','sell')])
    of=lambda D,names:[t for s in names for t in D[s]['new-york'][1]]; both=[s for s in long if s in N]; since={s:N[s]['new-york'][0] for s in both}
    line('live symbols, day',of(N,both)); line('same days, as above',[t for s in both for t in R[s]['new-york'][1] if t[0]>=since[s]])
    if W: line('live symbols, nights',of(W,both))
    line('only live symbols',of(R,[s for s in listed if s not in long and s in R]))
    if '--look' not in sys.argv:
        # A test of the app compares this with orb.py, so that these figures are never those of older rules.
        rules=hashlib.sha256((APP.parent/'orb.py').read_text(encoding='utf-8').encode()).hexdigest()
        entry=lambda f,q:json.dumps({'since':str(f),'buy':side([t for t in q if t[2]>0]),'sell':side([t for t in q if t[2]<0])})
        APP.write_text(f'{{\n "rules": "{rules}",\n'+',\n'.join(f' "{k}": {{\n'+',\n'.join(f'  "{s}": {entry(*v)}' for s,v in d.items())+'\n }' for k,d in new.items())+'\n}\n',encoding='utf-8',newline='\n')
