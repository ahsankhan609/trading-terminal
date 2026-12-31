"""5-minute candles of the symbols that trade around the clock, which the live signals use. Read only. python load24.py -> px24/

Needs shares24.txt: a line with the short and the full name of each share, from the table trade_markets. IC Markets has these
candles only since April 2026, and for many shares since June or July. Small requests with pauses, so that the app is served first.
"""
import asyncio,datetime as dt,pathlib
import numpy as np
from macro_terminal.candles import ICMARKETS_CLOCK as K,server_to_utc,utc_to_server
from macro_terminal.config import HelperConfig
from macro_terminal.mt5 import Mt5Link
HERE=pathlib.Path(__file__).parent; FIRST=dt.datetime(2026,4,10,tzinfo=dt.UTC); END=dt.datetime(2026,12,31,tzinfo=dt.UTC)
async def main():
    l=Mt5Link(HelperConfig().icmarkets_terminal,provider='mt5_icmarkets'); await l.connect(); (HERE/'px24').mkdir(exist_ok=True)
    try:
        for line in open(HERE/'shares24.txt'):
            s,name=line.split(); f=HERE/'px24'/f'{s}.npz'
            if f.exists(): continue
            rows=[]; end=END; empty=0
            while end>FIRST and empty<3:
                a=end-dt.timedelta(days=4); r=await l.call('candles_between',name,'5m',utc_to_server(a,K),utc_to_server(end,K),timeout=60)
                rows+=r; empty=0 if r else empty+1; end=a; await asyncio.sleep(.05)
            if not rows: print(s,'nothing',flush=True); continue
            rows.sort(); np.savez_compressed(f,x=np.array([[server_to_utc(r[0],K).timestamp(),*r[1:6],r[6] if r[6] else np.nan] for r in rows])); print(s,len(rows),server_to_utc(rows[0][0],K).date(),flush=True)
    finally: await l.stop()
asyncio.run(main())
