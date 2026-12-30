"""The user's rules once more, written differently: candle by candle, both trades in one loop. Without costs of nights and commission."""
import csv,pickle,sys
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
Z=ZoneInfo('America/New_York'); sym=sys.argv[1]; bars=[]
for r in csv.reader(open('markets.csv')):
    if r[0]==sym and r[1]=='5m': bars.append((int(r[2]),*map(float,r[3:7]),float(r[8])))
ref=pickle.load(open(f'out5/{sym}.pkl','rb')); want={(t.day,t.no):t for t in ref['trades']['yours']}; days=set(ref['box'])
live=[]; done={}; day=None
import statistics; med=statistics.median(b[5]/b[4] for b in bars if b[5])
for ts,o,h,l,c,sp in bars:
    sp=sp or med*c; n=datetime.fromtimestamp(ts,Z); k=n.hour*60+n.minute; d=str(n.date())
    for t in live[:]:                                   # open trades first
        s=t['s']; O,H,L,C=(o,h,l,c) if s>0 else (o+sp,h+sp,l+sp,c+sp); price=None
        if (L<=t['sl'] if s>0 else H>=t['sl']): price=min(O,t['sl']) if s>0 else max(O,t['sl'])
        elif (H>=t['tp'] if s>0 else L<=t['tp']): price=max(O,t['tp']) if s>0 else min(O,t['tp']); t['won']=True
        elif not t['be'] and (H>=t['one'] if s>0 else L<=t['one']):
            t['be']=True; t['sl']=t['e']
            if (C-t['e'])*s<=0: price=t['e']
        if price is not None: done[t['id']]=(t['e'],price); live.remove(t)
    if d in days and k==570: day,hi,lo,cnt,inside,last,first=d,h,l,0,True,0,None
    if d!=day: continue
    if 570<k<600: hi,lo=max(hi,h),min(lo,l)
    if 600<=k<=950:
        s=1 if c>hi else -1 if c<lo else 0
        if s==0: inside=True
        elif (inside or s!=last) and cnt<2 and not (first and first.get('won')):
            e=c+(sp if s>0 else 0); mid=(hi+lo)/2; r=(e-mid)*s; cnt+=1; inside=False; last=s
            t=dict(id=(d,cnt),s=s,e=e,sl=mid,tp=e+1.5*r*s,one=e+r*s,be=False); live.append(t); first=first or t
closed={k:t for k,t in want.items() if t.why!='open'}
bad=[k for k,t in closed.items() if k not in done or abs(done[k][0]-t.entry)>1e-6 or abs(done[k][1]-t.exit)>1e-6]
print(sym,'trades',len(closed),'second program',len(done),'different',len(bad),bad[:3])
