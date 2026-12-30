from engine import *
o=daily('NVDA'); x,m,days,sp=load('NVDA.NAS',o); bx=boxes(x,m,days,o,'NVDA'); print('splits',sp,'days scaled')
def at(i): return dt.datetime.fromtimestamp(x[i,0],dt.timezone(dt.timedelta(hours=5))).strftime('%d %b %H:%M')
for (d,_,_),b in zip(days,bx):
    if d>='2026-12-07' and b: print(d,'box',round(b[1],2),round(b[0],2))
for t in simulate(x,m,days,bx,VARIANTS[0]):
    if t.day>='2026-12-07': print(t.day,'BUY ' if t.side>0 else 'SELL',t.no,'closed',at(t.i),'at',round(t.entry,2),'SL',round(t.stop,2),'TP',round(t.target,2),'->',t.why,at(t.j),round(t.r,2),'R')
