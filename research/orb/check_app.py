"""The app's own rules (backend/macro_terminal/orb.py) against the tested trades."""
import csv,pickle,sys,statistics
from datetime import datetime,timezone,date
from collections import defaultdict
from macro_terminal.orb import *
sym=sys.argv[1]; raw=[(int(r[2]),*map(float,r[3:7]),float(r[8])) for r in csv.reader(open('markets.csv')) if r[0]==sym and r[1]=='5m']; raw.sort()
med=statistics.median(b[5]/b[4] for b in raw if b[5]); bars=[Bar(datetime.fromtimestamp(t,timezone.utc),o,h,l,c,s or med*c) for t,o,h,l,c,s in raw]
ref=pickle.load(open(f'out5/{sym}.pkl','rb')); days=defaultdict(list); at={b.ts:i for i,b in enumerate(bars)}
for b in bars: days[b.ts.astimezone(NEW_YORK).date()].append(b)
want={(t.day,t.no):t for t in ref['trades']['yours']}; got={}
for d in ref['box']:
    s,e=session(date.fromisoformat(d))
    for x in signals_of(date.fromisoformat(d),[b for b in days[date.fromisoformat(d)] if s<=b.ts<e]): got[d,x.number]=(x,follow(x,bars[at[x.at-STEP]+1:],State()))
E={'tp':'win'}; bad=[]
for k,t in want.items():
    if k not in got: bad.append((k,'missing')); continue
    x,s=got[k]
    if abs(x.entry-t.entry)>1e-6 or abs(x.stop-t.stop)>1e-6 or (t.why=='open')!=(s.result is None): bad.append((k,'other')); continue
    if s.result and abs(s.exit-t.exit)>1e-6: bad.append((k,s,t))
print(sym,len(want),len(got),'different',len(bad),bad[:2],'whole-day check:',sum(1 for d in days if d.weekday()<5 and str(d) not in ref['box'] and signals_of(d,days[d])))
