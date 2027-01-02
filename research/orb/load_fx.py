"""5-minute candles of IC Markets for ten currency pairs. Read only. python load_fx.py -> data/orb/fxic/

MetaTrader 5 gives only the newest 100,000 candles, so they begin at the end of August 2025 (fxcm.py has the years before). 29 December 2026
is the last day: from the 30th on there are live signals. Small requests with pauses, so that the app is served first.
"""
import asyncio,datetime as dt,pathlib
import numpy as np
from fxcm import PAIRS
from macro_terminal.candles import ICMARKETS_CLOCK as K,server_to_utc,utc_to_server
from macro_terminal.config import HelperConfig
from macro_terminal.mt5 import Mt5Link
HERE=pathlib.Path(__file__).parent; FIRST=dt.datetime(2025,8,22,tzinfo=dt.UTC); END=dt.datetime(2026,12,30,tzinfo=dt.UTC)
async def main():
    l=Mt5Link(HelperConfig().icmarkets_terminal,provider='mt5_icmarkets'); await l.connect(); (HERE/'fxic').mkdir(exist_ok=True)
    try:
        for s in PAIRS:
            f=HERE/'fxic'/f'{s}.npz'
            if f.exists(): continue
            added=(await l.call('look',s,timeout=30))[-1]; rows=[]; end=END
            while end>FIRST:
                a=max(FIRST,end-dt.timedelta(days=5)); rows+=await l.call('candles_between',s,'5m',utc_to_server(a,K),utc_to_server(end,K),timeout=60); end=a; await asyncio.sleep(.03)
            if added: await l.call('forget',[s],timeout=30)
            rows.sort(); x=np.array([[server_to_utc(r[0],K).timestamp(),*r[1:6],r[6] if r[6] else np.nan] for r in rows]); np.savez_compressed(f,x=x); print(s,len(x),server_to_utc(rows[0][0],K),'spread known',round(float(np.isfinite(x[:,6]).mean()),3),flush=True)
    finally: await l.stop()
asyncio.run(main())
