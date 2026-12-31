"""Nasdaq/NYSE 5-minute candles of the last 60 days from Yahoo for all shares, to yf5/. Then: are they final one minute later?"""
import asyncio,time,json,datetime as dt
from pathlib import Path
from macro_terminal.yahoo import Yahoo
L=[l.split()[0] for l in open('shares24.txt')]; Path('yf5').mkdir(exist_ok=True)
async def main():
    y=Yahoo(); gate=asyncio.Semaphore(6); t0=time.time(); bad=[]
    async def get(s,**k):
        async with gate:
            try: r=await y._chart(s,**k)
            except Exception as e: bad.append((s,type(e).__name__)); return None
            return r
    async def full(s):
        r=await get(s,interval='5m',range='60d',includePrePost='false')
        if r and r.get('timestamp'):
            q=r['indicators']['quote'][0]; json.dump([[t,*(q[k][i] for k in('open','high','low','close'))] for i,t in enumerate(r['timestamp'])],open(f'yf5/{s}.json','w'))
        elif r is not None: bad.append((s,'empty'))
    await asyncio.gather(*map(full,L)); print('all',len(L),'in',round(time.time()-t0,1),'s; failed',bad)
    now=time.time(); mark=now-now%300+300
    if mark+60-now>75: mark-=300
    await asyncio.sleep(max(0,mark+60-time.time()))
    async def window(s):
        r=await get(s,interval='5m',period1=int(mark-1800),period2=int(mark+1),includePrePost='false'); 
        if not r or not r.get('timestamp'): return None
        q=r['indicators']['quote'][0]; v=[(q['high'][i],q['low'][i]) for i,t in enumerate(r['timestamp']) if mark-1800<=t<mark and q['high'][i]]
        return (max(a for a,_ in v),min(b for _,b in v)) if v else None
    t=time.time(); a=dict(zip(L,await asyncio.gather(*map(window,L)))); print('one minute after',dt.datetime.fromtimestamp(mark,dt.UTC),'took',round(time.time()-t,1),'s; none:',[s for s in L if not a[s]])
    json.dump([mark,a],open('yf5_minute.json','w')); await y.close()
asyncio.run(main())
