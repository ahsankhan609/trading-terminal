"""Yahoo: full 5-minute candles of 58 days for the check of the box, and daily prices of the NYSE shares."""
import asyncio, csv, datetime as dt, json, httpx, sys
from zoneinfo import ZoneInfo
from load import nas, ny, HERE
U='https://query1.finance.yahoo.com/v8/finance/chart/'; Z=ZoneInfo('America/New_York')
async def main():
    async with httpx.AsyncClient(headers={'User-Agent':'Mozilla/5.0 (compatible; personal feed reader)'},timeout=20) as c:
        gate=asyncio.Semaphore(4)
        async def get(s,i,r):
            async with gate:
                a=await c.get(U+s.split('.')[0],params={'interval':i,'range':r}); await asyncio.sleep(.3)
                if a.status_code!=200: print(s,i,a.status_code); return None
                return a.json()['chart']['result'][0]
        five='NVDA AAPL MSFT AMZN GOOG AMD TSLA AVGO NFLX COST ADBE INTC PEP QCOM TXN AMGN SBUX GILD BKNG MU'.split()
        for s,a in zip(five,await asyncio.gather(*(get(s,'5m','58d') for s in five))):
            if a: json.dump(a,open(HERE/'yf'/f'{s}.json','w'))
        with open(HERE/'daily_ny.csv','w',newline='') as f:
            w=csv.writer(f)
            for s,a in zip(ny,await asyncio.gather(*(get(s,'1d','1y') for s in ny))):
                if not a: continue
                q=a['indicators']['quote'][0]
                for t,*p in zip(a['timestamp'],q['open'],q['high'],q['low'],q['close']):
                    if None not in p: w.writerow([s.split('.')[0],'yahoo',dt.datetime.fromtimestamp(t,Z).date(),*p])
asyncio.run(main())
