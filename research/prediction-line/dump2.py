import asyncio, base64, io, numpy as np
from macro_terminal.config import Config
from macro_terminal.backup_file import connect_to
from macro_terminal.database import prepare
from macro_terminal.study_home import load, table
from macro_terminal import study_goods as G
async def main():
    db = await connect_to(Config()); await db.execute("SET default_transaction_read_only = on"); await prepare(db)
    s, e = await load(db, None); out={}
    w = await G.load(db, s, e)
    for kind in ("index","share","metals","energy"):
        t = G.table(w,kind) if kind in G.FACTS else table(s,e,kind)
        if kind!="index": out |= {f"{kind}_facts":t.facts, f"{kind}_sizes":t.sizes, f"{kind}_others":t.others}
        out |= {f"{kind}_symbol":t.symbol, f"{kind}_symbols":np.array(t.symbols), f"{kind}_day":t.day, f"{kind}_moves":t.moves}
        for x in t.symbols:
            q = G.one_path(w.goods[x])[0] if kind in G.FACTS else s[kind,x]
            out[f"{kind}/{x}/day"]=q.day; out[f"{kind}/{x}/close"]=q.close
    r=await db.fetch("SELECT s.kind,s.symbol,m.day,p.ahead,p.method,p.chance FROM study_predictions p JOIN study_moments m ON m.id=p.moment_id JOIN study_series s ON s.id=m.series_id WHERE s.symbol IN ('AAPL','NVDA','DE40') AND NOT p.against AND NOT m.live")
    out["st_key"]=np.array([f"{x['kind']}/{x['symbol']}/{x['day']}/{x['ahead']}/{x['method']}" for x in r]); out["st"]=np.array([x["chance"] for x in r])
    b=io.BytesIO(); np.savez_compressed(b,**out); print(base64.b64encode(b.getvalue()).decode()); await db.close()
asyncio.run(main())
