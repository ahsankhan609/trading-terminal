"""Puts every trade of the last backtest (trades.pkl) into the database of the app, as the table backtest_trades.

python store.py, after backtest.py, and after the app was started with the same rules. Needs the .env of the project.
What is there is replaced in one step, so a failure changes nothing. The signals of the app are not touched."""
import asyncio,os,pathlib,pickle
import asyncpg
os.environ.setdefault('MT_API_TOKEN','not-used-by-this-program')
from macro_terminal import backtests
from macro_terminal.config import Config
HERE=pathlib.Path(__file__).parent
COLUMNS='strategy market_id session day number side at entry stop closed_at exit moved_at half ran_at result r box source ended_by doubts'.split()
async def main():
    saved=pickle.loads((HERE/'trades.pkl').read_bytes()); c=Config()
    assert saved['rules']==backtests.drawn()['rules'] and saved['tested_at']==backtests.drawn()['tested_at'],'trades.pkl is not of the results that the app shows: run backtest.py again'
    pool=await asyncpg.create_pool(host=c.db_host,port=c.db_port,database=c.db_name,user=c.db_user,password=c.db_password.get_secret_value(),min_size=1,max_size=2)
    await backtests.refresh(pool); ids={r['symbol']:r['id'] for r in await pool.fetch('SELECT id, symbol FROM trade_markets')}
    rows=[('orb',ids[s],key,day,number,side,at,entry,stop,ended,out,moved,half,ran,result,float(r),box,source,by,doubts) for source,s,key,day,number,side,result,r,at,ended,box,_,entry,stop,out,moved,half,ran,by,doubts in saved['trades']]
    async with pool.acquire() as conn,conn.transaction():
        await conn.execute("DELETE FROM backtest_trades WHERE strategy = 'orb'")
        await conn.copy_records_to_table('backtest_trades',records=rows,columns=COLUMNS)
    # The same sums as on the screens, so the two cannot tell different stories.
    for r in await pool.fetch("SELECT session, count(*) AS n, avg((result <> 'loss')::int)::float8 AS won, avg(r) AS r FROM backtest_trades GROUP BY session ORDER BY session"): print(f"{r['session']:9s}{r['n']:8d} won {r['won']:.1%} {r['r']:+.3f}R")
    print('size',await pool.fetchval("SELECT pg_size_pretty(pg_total_relation_size('backtest_trades'))")); await pool.close()
asyncio.run(main())
