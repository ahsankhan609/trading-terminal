import asyncio, base64, io, sys, numpy as np
from macro_terminal.config import Config
from macro_terminal.backup_file import connect_to
from macro_terminal.database import prepare
from macro_terminal.study_home import load, table
async def main():
    db = await connect_to(Config())
    await db.execute("SET default_transaction_read_only = on")
    await prepare(db)
    s, e = await load(db, None)
    t = table(s, e, "index")
    out = dict(symbol=t.symbol, symbols=np.array(t.symbols), day=t.day, facts=t.facts, moves=t.moves, others=t.others, sizes=t.sizes)
    for x in ("USTEC","US500"):
        for k in ("day","open","high","low","close"): out[f"{x}_{k}"] = getattr(s["index",x],k)
    r = await db.fetch("SELECT s.symbol,m.day,m.live,p.ahead,p.method,p.chance,p.low,p.high FROM study_predictions p JOIN study_moments m ON m.id=p.moment_id JOIN study_series s ON s.id=m.series_id WHERE s.kind='index' AND s.symbol IN ('USTEC','US500') AND NOT p.against")
    out["st_symbol"]=np.array([x["symbol"] for x in r]); out["st_day"]=np.array([x["day"] for x in r],"datetime64[D]")
    out["st_live"]=np.array([x["live"] for x in r])
    out["st"]=np.array([[x[k] for k in ("ahead","method","chance","low","high")] for x in r],float)
    b=io.BytesIO(); np.savez_compressed(b,**out); print(base64.b64encode(b.getvalue()).decode()); await db.close()
asyncio.run(main())
