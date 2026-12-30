"""Fills a database of its own, mt_demo_orb, with real candles since October, and has the app trade them."""
import asyncio,csv,sys,time
from datetime import datetime,timedelta,UTC
sys.path.insert(0,'../../backend')
import asyncpg
from macro_terminal import trading as T, paper
from macro_terminal.config import Config
from macro_terminal.database import Database
N='mt_demo_orb'
async def main():
    base=Config(api_token='x'*20,prices=False,news=False)
    a=await asyncpg.connect(host=base.db_host,port=base.db_port,user=base.db_user,password=base.db_password.get_secret_value(),database='postgres')
    await a.execute(f'DROP DATABASE IF EXISTS {N} WITH (FORCE)'); await a.execute(f'CREATE DATABASE {N}'); await a.close()
    db=Database(base.model_copy(update={'db_name':N})); job=asyncio.create_task(db.supervise())
    while db.status.state!='connected': await asyncio.sleep(.2)
    ids={r['symbol']:r['id'] for r in await db.pool.fetch('SELECT * FROM trade_markets')}; since=datetime(2026,10,1,tzinfo=UTC); rows=[]
    for r in csv.reader(open('markets.csv')):
        if r[1]=='5m' and int(r[2])>=since.timestamp(): rows.append((ids[r[0]],datetime.fromtimestamp(int(r[2]),UTC),*map(float,r[3:7]),float(r[8]) or None))
    async with db.pool.acquire() as c: await c.copy_records_to_table('trade_candles',records=rows)
    await db.pool.execute("UPDATE paper_accounts SET created_at=$1",since)
    await db.pool.execute("INSERT INTO paper_accounts (name,notes,currency,start_balance,strategies,risk,most_risk,commission,commission_buy,commission_sell,slippage,nights,created_at) VALUES ('Small and real','Percent costs','USD',2000,'{orb}',.01,.02,'percent',.02,.02,.5,true,$1)",since)
    T.LATE=timedelta(days=9999); t=T.Trading(db,None); t._markets=[T.Market(**r) for r in await db.pool.fetch('SELECT id,symbol,broker_symbol,name,kind,decimals FROM trade_markets ORDER BY id')]
    s=time.time(); await t.evaluate(); print('ready',flush=True); print('candles',len(rows),'evaluated in',round(time.time()-s,1),'s; again:',end=' '); s=time.time(); await t.evaluate(); print(round(time.time()-s,2),'s')
    # the same money, calculated once more in another way
    for acc in await db.pool.fetch('SELECT * FROM paper_accounts ORDER BY id'):
        q=await db.pool.fetch("SELECT s.*,t.*,m.night_buy,m.night_sell,m.symbol FROM paper_trades t JOIN signals s ON s.id=t.signal_id JOIN trade_markets m ON m.id=s.market_id WHERE account_id=$1 AND t.state='closed' ORDER BY t.closed_at,s.id",acc['id'])
        bal=acc['start_balance']; worst=0
        S={x['id']:x['exit'] for x in await db.pool.fetch('SELECT id,exit FROM signals')}
        for r in q:
            sl=acc['slippage']*r['spread']; stop=0 if r['result']=='win' else sl; sd=r['side']; en=r['entry']+sd*sl; ex=S[r['signal_id']]-sd*stop
            n=((r['closed_at'].astimezone(T.NEW_YORK)+timedelta(hours=7)).date()-(r['at'].astimezone(T.NEW_YORK)+timedelta(hours=7)).date()).days
            com=2 if acc['commission']=='order' else (en+ex)*r['units']*.0002
            bal+=(ex-en)*sd*r['units']-com-n*(r['night_buy'] if sd>0 else r['night_sell'])*r['units']*en; worst=max(worst,abs(bal-r['balance']))
        k=await db.pool.fetch('SELECT state,reason,count(*) FROM paper_trades WHERE account_id=$1 GROUP BY 1,2',acc['id']); print(acc['name'],round(bal,2),'difference at most',round(worst,6),[tuple(x) for x in k])
    job.cancel()
asyncio.run(main())
