"""The backtest that the app shows. Entries and exits both come from the engine of the app (engine/src/lib.rs, with the numbers of orb.py), so they cannot differ from the live rules.

python backtest.py: every instrument and session, writes orb_backtest.json and orb_backtest_results.json.gz (what the Dashboard draws)
of ../../backend/macro_terminal, and trades.pkl here: every single trade, which store.py puts into the database
python backtest.py --look: only prints. --nights: also what the live symbols would do with their nights
Run it again after every change of orb.py or of the engine, which has to be built first: cargo build --release, in engine/. The prices are those of load.py, yf.py and yf2.py, sessions.csv, and load_fx.py and fxcm.py.

IC Markets has no candle of a share at 09:30 and at 15:55, except in the symbols that trade around the clock, which begin in
April 2026 or later. Both are put back here: the first from the box of engine.boxes() and the official opening, the last from the
official close. Without the last one, a trade could not begin at 15:50, and one that ran until the end of the session was only
closed on the next morning.

The app follows shares only in regular hours, so these candles are enough. A few shares exist only as a symbol that trades around the
clock: they are tested on the candles of load24.py, without their nights, for a much shorter time.

Currency pairs: the candles of FXCM until August 2025 and those of IC Markets after that, never in one series. Both with the spread of
IC Markets, which the live signals pay, and without a commission, as the user decided. It is also printed what the spread of FXCM and
the usual commission of such an account (3.50 dollars a lot and side) would change.
"""
import gzip,hashlib,json,pickle,re,sys,time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from engine import *
import markets
from macro_terminal import orb_engine,orb_results
from macro_terminal.orb import Bar,CURRENCIES,ORB_NEW_YORK,SESSIONS,STEP,WON,session
from macro_terminal.hours import share_hours
from macro_terminal.trading import ends_of,in_hours,is_split,trades_on
APP=HERE/'../../backend/macro_terminal/orb_backtest.json'; LAST=dt.date(2026,12,29); FEE1=1/250; SHARE=(.0598/360,-.0098/360)
DRAWN=APP.with_name('orb_backtest_results.json.gz'); POINTS=200; NEW=dt.date(2025,9,1)  # from here on the currencies have candles of IC Markets
# Symbols, names and kinds as in the app, and of the currencies what a night and the usual spread cost.
LISTED={m[0]:(m[2].replace("''","'"),m[3]) for f in ('0037_paper_trading','0043_nasdaq_100_shares','0047_forex_and_closes_on_the_chart') for m in re.findall(r"\('([A-Z0-9]+)', '([^']+)', '((?:[^']|'')+)', (?:'(\w+)', )?\d",(APP.parent/'migrations'/f'{f}.sql').read_text(encoding='utf-8'))}
PAIRS={m[0]:tuple(map(float,m[1:])) for m in re.findall(r"\('([A-Z]+)', '[A-Z]+', '[A-Z /]+', 'fx', \d, ([-.\d]+), ([-.\d]+), 1000, '[A-Z]+', ([.\d]+)\)",(APP.parent/'migrations/0047_forex_and_closes_on_the_chart.sql').read_text(encoding='utf-8'))}
DOLLAR=dict(JPY=162.97,CHF=.8746,CAD=1.4465,USD=1)  # its worth at the end of 2026, only for the commission that is printed
at=lambda t:dt.datetime.fromtimestamp(int(t),dt.UTC)
bar=lambda r:Bar(at(r[0]),*map(float,r[1:5]),float(r[6]))
@cache
def official():
    """engine.daily() for all shares at once."""
    d=defaultdict(dict)
    for f in ('daily.csv','daily_ny.csv'):
        for l in open(HERE/f): s,_,day,*p=l.strip().split(','); d[s][day]=tuple(map(float,p[:4]))
    return d
def rows(x):
    """Candles of load.py and load_fx.py as the engine wants them."""
    out=np.empty(len(x),orb_engine.BAR)
    for name,n in zip(orb_engine.BAR.names,(0,1,2,3,4,6)): out[name]=x[:,n]
    return out
@cache
def evenings():
    """Every 17:00 in New York, when a night is paid. As nights_between() in paper.py."""
    first=dt.date(2011,12,1); return np.array([dt.datetime.combine(first+dt.timedelta(n),dt.time(17),NY).timestamp() for n in range(5600)])
def signals(x,days,rules,cost,splits=()):
    share=cost==SHARE; found=orb_engine.trades(x,days,rules,ends_of(rules,share=share),splits,day_ends=share)
    return found[[in_hours(at(t)) for t in found['signal']['at']]] if share and len(found) else found  # as in trading.py: none at 13:00 of a short day
def paid(found,days,cost,fee=FEE1):
    """All closed trades: day, number, side, result, R after costs, when it began and ended, height of the box, risk, and the prices and times of TRADE."""
    found=found[found['state']['result']>0]; s,e=found['signal'],found['state']; night=lambda t:np.searchsorted(evenings(),t,'right')
    a=night(s['at']); ends=(night(e['closed_at'])-a).tolist(); mids=(night(np.where(e['moved_at']>0,e['moved_at'],e['closed_at']))-a).tolist(); out=[]
    for (n,signal,state,doubts),end,mid in zip(found.tolist(),ends,mids):
        _,side,began,entry,stop,_,high,low,_=signal; e=orb_engine.state_of(state)
        nights=(mid+end)/2; r=e.r-fee*(3 if e.moved_at else 2)-nights*cost[side<0]*entry/abs(entry-stop)
        out.append((days[n],signal[0],side,e.result,r,at(began),e.closed_at,(high-low)/entry,abs(entry-stop),entry,stop,e.exit,e.moved_at,e.half,e.ran_at,e.ended_by,orb_engine.doubts_of(doubts)))
    return out
def test(bars,days,rules,cost,splits=(),fee=FEE1):
    """bars: in order. days: of the session, in its own calendar.
    splits: the first candles after a split of the share. Like in the app, a trade that is open then does not count."""
    return paid(signals(orb_engine.bars_of(bars),days,rules,cost,splits),days,cost,fee)
def whole(day,part,box,prices):
    """The candles of a share on one day, with the first and the last one."""
    opens,ends=session(day,ORB_NEW_YORK)[0],share_hours(day)[1]; o,_,_,c=prices or (part[0].open,0,0,part[-1].close); H,L=box[:2]; first,last=part[0],part[-1]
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
def pair(job):
    """A currency pair in one year of FXCM, or at IC Markets (year 0). own: with the spread of FXCM."""
    sym,year,own=job; buy,sell,usual=PAIRS[sym]
    if year:
        parts=[f for y in (year,year+1) if (f:=HERE/'fxcm'/f'{sym}_{y}.npz').exists()]
        if not (HERE/'fxcm'/f'{sym}_{year}.npz').exists(): return sym,year,own,{},0
        x=np.concatenate([np.load(f)['x'] for f in parts]); stop=dt.datetime(year+1,2,15,tzinfo=dt.UTC).timestamp(); x=x[x[:,0]<stop]; d0,d1=dt.date(year,1,1),min(dt.date(year,12,31),NEW-dt.timedelta(1))
        if not own: x[:,6]=usual
    else: x=np.load(HERE/'fxic'/f'{sym}.npz')['x']; x[:,6]=np.where(np.isfinite(x[:,6]),x[:,6],usual); d0,d1=NEW,LAST
    x=x[np.argsort(x[:,0],kind='stable')]; x=x[np.unique(x[:,0],return_index=True)[1]]; out={}; left=0; x=rows(x)
    for key,rules in SESSIONS.items():
        days=[d for k in range((d1-d0).days+1) if trades_on(d:=d0+dt.timedelta(k),rules)]; found=signals(x,days,rules,(buy,sell)); out[key]=paid(found,days,(buy,sell),0); left+=int((found['state']['result']==0).sum())
    return sym,year,own,out,left
def draw(job):
    """One view of the Dashboard."""
    key,rows,markets=job; return key,json.dumps(rounded(orb_results.results(rows,markets,POINTS).model_dump(mode='json')),separators=(',',':'))
def rounded(x): return round(x,4) if isinstance(x,float) else [rounded(v) for v in x] if isinstance(x,(list,tuple)) else {k:rounded(v) for k,v in x.items()} if isinstance(x,dict) else x
def views(new,p):
    rows=sorted((orb_results.Signal(s,LISTED[s][0],key,t[0],t[1],t[2],t[5],t[6],t[3],t[4],False,False,t[7]) for key,d in new.items() for s,(_,q) in d.items() for t in q),key=lambda r:(r.at,r.symbol))
    group=lambda s:{'share':'share','fx':'fx','':'share'}.get(LISTED[s][1],'other'); jobs=[]
    for period in ('','old','new'):
        for ses in ('',*SESSIONS):
            for name,want in (('',0),('buy',1),('sell',-1)):
                for kind in ('','share','fx','other'):
                    some=[r for r in rows if (not period or (r.day<NEW)==(period=='old')) and ses in ('',r.session) and want in (0,r.side) and kind in ('',group(r.symbol))]
                    jobs.append(('|'.join((period,ses,name,kind)),some,{k:sum(kind in ('',group(s)) for s in d) for k,d in new.items()}))
    return dict(p.map(draw,jobs,chunksize=1))
def side(q):
    c=Counter(t[3] for t in q); return dict(wins=sum(c[w] for w in WON),halves=c['half'],losses=c['loss'],r=round(sum(t[4] for t in q),2),worst=round(min((t[4] for t in q),default=0),2),best=round(max((t[4] for t in q),default=0),2))
def line(name,q,old=()):
    c=Counter(t[3] for t in q); n=len(q); r=np.array([t[4] for t in q]); k=sum(o['wins']+o['losses'] for o in old)
    was=f" | before {k:6d} won {sum(o['wins'] for o in old)/k:5.1%} {sum(o['r'] for o in old)/k:+.3f}R" if k else ''
    print(f"{name:38s}{n:7d} won {(c['win']+c['half'])/n:5.1%} (1.5R {c['win']/n:5.1%}, only 1R {c['half']/n:5.1%}) {r.mean():+.3f}R +- {r.std()/n**.5:.3f}{was}")
if __name__=='__main__':
    began=time.perf_counter(); clock=lambda what:print(f'{what}: {time.perf_counter()-began:.0f} s',file=sys.stderr)
    old=json.loads(APP.read_text(encoding='utf-8'))
    listed=[l.split()[0] for l in open(HERE/'shares24.txt')]; long=[s for s in listed if any((HERE/'px').glob(f'{s}.*npz'))]
    years=range(2012,2026); own='--look' not in sys.argv
    with ProcessPoolExecutor(6) as p:
        a=p.map(market,markets.NAMES); b=p.map(share,long); c=p.map(live,listed); n=p.map(live,listed,[True]*len(listed)) if '--nights' in sys.argv else ()
        x=p.map(pair,[(s,y,o) for o in (False,True) for s in PAIRS for y in ((*years,0) if not o else years)]); R=dict([*a,*b]); N={s:v for s,v in c if v}; W={s:v for s,v in n if v}; F=defaultdict(list); left=0
        for s,y,o,d,k in x:
            left+=k
            for key,q in d.items(): F[s,key,'own' if o else 'old' if y else 'new']+=q
    for s in PAIRS: R[s]={key:(min(t[0] for t in q),q) for key in SESSIONS if (q:=F[s,key,'old']+F[s,key,'new'])}
    with open(HERE/'forex.pkl','wb') as f: pickle.dump(dict(F),f)  # for forex.py
    clock('all trades')
    print(len(PAIRS),'currency pairs,',left,'signals without an end in the candles that were there')
    R|={s:v for s,v in N.items() if s not in R}; order=[*markets.NAMES,*PAIRS,*listed]
    new={key:{s:R[s][key] for s in order if key in R.get(s,())} for key in SESSIONS}
    for key,d in new.items():
        for part,want in (('six markets',True),('shares',False)):
            some=[s for s in d if s not in PAIRS and (s in markets.NAMES)==want]
            if want: [line(f'{s} {key}',d[s][1],[old[key][s][k] for k in ('buy','sell') if s in old[key]]) for s in some]
            if some: line(f'{part} {key}',[t for s in some for t in d[s][1]],[old[key][s][k] for s in some if s in old[key] for k in ('buy','sell')])
        lots=lambda s,t:7e-5*DOLLAR[s[3:]]/t[8]  # of a whole trade, in risks
        for s in (*PAIRS,''):
            pick=lambda part:[(n,t) for n in PAIRS if s in ('',n) for t in F[n,key,part]]; name=s or 'ALL PAIRS'
            for part,text in (('old','2012-2025'),('own','.. FXCM spread'),('new','since Sep 2025')):
                if q:=pick(part): line(f'{name} {key} {text}',[t for _,t in q])
            if q:=pick('new'): line(f'{name} {key} .. 7$ a lot',[(*t[:4],t[4]-lots(n,t)) for n,t in q])
    of=lambda D,names:[t for s in names for t in D[s]['new-york'][1]]; both=[s for s in long if s in N]; since={s:N[s]['new-york'][0] for s in both}
    line('live symbols, day',of(N,both)); line('same days, as above',[t for s in both for t in R[s]['new-york'][1] if t[0]>=since[s]])
    if W: line('live symbols, nights',of(W,both))
    line('only live symbols',of(R,[s for s in listed if s not in long and s in R]))
    if '--look' not in sys.argv:
        # A test of the app compares this with orb.py and the engine, so that these figures are never those of older rules.
        rules=hashlib.sha256(''.join(f.read_text(encoding='utf-8') for f in (APP.parent/'orb.py',HERE/'../../engine/src/lib.rs')).encode()).hexdigest()
        entry=lambda f,q:json.dumps({'since':str(f),'buy':side([t for t in q if t[2]>0]),'sell':side([t for t in q if t[2]<0])})
        APP.write_text(f'{{\n "rules": "{rules}",\n'+',\n'.join(f' "{k}": {{\n'+',\n'.join(f'  "{s}": {entry(*v)}' for s,v in d.items())+'\n }' for k,d in new.items())+'\n}\n',encoding='utf-8',newline='\n')
        when=dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()
        with open(HERE/'trades.pkl','wb') as f: pickle.dump({'rules':rules,'tested_at':when,'trades':[('fxcm' if s in PAIRS and t[0]<NEW else 'icmarkets',s,key,*t) for key,d in new.items() for s,(_,q) in d.items() for t in q]},f)
        with ProcessPoolExecutor(6) as p: found=views(new,p)
        DRAWN.write_bytes(gzip.compress(json.dumps({'rules':rules,'tested_at':when}|found).encode(),9,mtime=0)); print('Dashboard:',len(found),'views,',DRAWN.stat().st_size//1000,'KB'); clock('with the Dashboard')
