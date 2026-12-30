"""5-minute candles of IC Markets for the shares of the test. Read only. python load.py part parts"""
import asyncio, csv, json, shutil, sys, time, datetime as dt, pathlib
import numpy as np
from macro_terminal.config import HelperConfig
from macro_terminal.mt5 import Mt5Link, Mt5RequestFailed
from macro_terminal.candles import server_to_utc, ICMARKETS_CLOCK as K
HERE=pathlib.Path(__file__).parent
offered={x[0] for x in json.load(open(HERE/'symbols.json'))}
nas=[]
for r in csv.reader(open(HERE/'members.txt')):
    if len(r)==4 and r[0].isupper() and r[2][:1] in '-12':
        n=(r[1] if r[1] and not r[1].endswith('-24') else r[0]+'.NAS')
        if n in offered and n not in nas: nas.append(n)
NY='JPM V MA UNH XOM CVX JNJ PG HD KO BAC WFC GS MS C DIS NKE MCD CAT BA GE IBM CRM ORCL LLY ABBV MRK PFE TMO ABT DHR VZ T UPS LOW TGT WMT F GM UBER SNOW SQ SHOP PLTR COIN BABA TSM DELL NOW ACN AXP BLK SPGI RTX LMT DE COP SLB FCX NEM NEE'.split()
ny=[n+'.NYSE' for n in NY if n+'.NYSE' in offered]
part,parts=(int(sys.argv[1]),int(sys.argv[2])) if len(sys.argv)>2 else (0,1)
todo=(nas+ny)[part::parts]
def sec(d): return int(d.timestamp())
async def main():
    l=Mt5Link(HelperConfig().icmarkets_terminal,provider='mt5_icmarkets'); await l.connect()
    for s in todo:
        f=HERE/'px'/f'{s}.npz'
        if f.exists(): continue
        if shutil.disk_usage('C:/').free<15e9: print('disk is getting full, stopped'); break
        t=time.time(); rows=[]; added=False; empty=0
        try:
            added=(await l.call('look',s,timeout=30))[-1]
            end=dt.datetime(2026,12,30,tzinfo=dt.UTC); a=dt.datetime(2023,3,20,tzinfo=dt.UTC)
            while end>a and empty<3:
                st=max(a,end-dt.timedelta(days=30))
                r=await l.call('candles_between',s,'5m',sec(st),sec(end),timeout=90)
                rows+=r; empty=0 if r else empty+1; end=st
            if added: await l.call('forget',[s],timeout=30)
        except Exception as e:
            print(s,'failed',type(e).__name__,flush=True)
            if not l.connected:
                await asyncio.sleep(5); await l.connect()
            continue
        if len(rows)<500: print(s,'too few',len(rows),flush=True); continue
        rows.sort(); x=np.array([[server_to_utc(r[0],K).timestamp(),*r[1:6],r[6] if r[6] else np.nan] for r in rows])
        np.savez_compressed(f,x=x); print(s,len(x),dt.datetime.fromtimestamp(x[0,0],dt.UTC).date(),round(time.time()-t,1),'s',flush=True)
    await l.stop(); print('part',part,'done')
if __name__=='__main__':
    if part==0: print(len(nas),'Nasdaq 100,',len(ny),'NYSE',flush=True)
    asyncio.run(main())
