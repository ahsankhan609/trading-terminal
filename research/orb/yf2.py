"""Yahoo for every share of the test: 5 minutes for 58 days, 1 hour for two years. python yf2.py 5m|1h"""
import asyncio, json, httpx, sys
from yf_common import HERE, ALL, U
I=sys.argv[1]; F={'5m':('yf','58d'),'1h':('yh','729d')}[I]
async def main():
    async with httpx.AsyncClient(headers={'User-Agent':'Mozilla/5.0 (compatible; personal feed reader)'},timeout=30) as c:
        gate=asyncio.Semaphore(3); bad=[]
        async def get(s):
            f=HERE/F[0]/f'{s}.json'
            if f.exists(): return
            async with gate:
                try:
                    a=await c.get(U+s,params={'interval':I,'range':F[1]}); await asyncio.sleep(.25)
                    if a.status_code==200: f.write_text(json.dumps(a.json()['chart']['result'][0]))
                    else: bad.append((s,a.status_code))
                except httpx.HTTPError as e: bad.append((s,type(e).__name__))
        await asyncio.gather(*(get(s) for s in ALL)); print(I,len(list((HERE/F[0]).glob('*.json'))),'files, failed:',bad)
asyncio.run(main())
