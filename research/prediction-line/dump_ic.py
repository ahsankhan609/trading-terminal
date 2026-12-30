import asyncio, base64, io, numpy as np
from macro_terminal.config import Config
from macro_terminal.backup_file import connect_to
from macro_terminal.database import prepare
from macro_terminal.study_home import load
from macro_terminal import study_goods as G
async def main():
    db=await connect_to(Config()); await db.execute("SET default_transaction_read_only = on"); await prepare(db); out={}
    s,e=await load(db,None); older=G.table(await G.load(db,s,e),"metals"); broker=G.table(await G.load(db,s,e,broker=True),"metals")
    p=G.both(older,broker,np.datetime64("2024-03-19")); t=p.school
    out|=dict(symbol=t.symbol,symbols=np.array(t.symbols),day=t.day,facts=t.facts,moves=t.moves,others=t.others,sizes=t.sizes,older=p.older,counts=p.counts)
    for x in("US100","US500","GOLD","SILVER"):
        r=await db.fetch("SELECT ((c.ts AT TIME ZONE 'America/New_York')+interval '7 hours')::date d,bid_open,bid_high,bid_low,bid_close FROM candles c JOIN instruments i ON i.id=c.instrument_id WHERE i.symbol=$1 AND timeframe='1d' AND c.ts+interval '24 hours'<now() ORDER BY c.ts",x)
        out[x+"_day"]=np.array([q[0] for q in r],"datetime64[D]"); out[x]=np.array([list(q)[1:] for q in r],float)
    r=await db.fetch("SELECT s.symbol,m.day,p.ahead,p.method,p.chance,p.low,p.high FROM study_predictions p JOIN study_moments m ON m.id=p.moment_id JOIN study_series s ON s.id=m.series_id WHERE s.kind='metals'")
    out["st_key"]=np.array([f"{q[0]}/{q[1]}/{q[2]}/{q[3]}" for q in r]); out["st"]=np.array([list(q)[4:] for q in r],float)
    b=io.BytesIO(); np.savez_compressed(b,**out); print(base64.b64encode(b.getvalue()).decode()); await db.close()
asyncio.run(main())
