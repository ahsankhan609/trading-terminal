"""python compare.py old.json: the trades of trades.pkl beside an older orb_backtest.json, by session and group."""
import json,pickle,sys
from collections import defaultdict
T=pickle.load(open('trades.pkl','rb'))['trades']; old=json.load(open(sys.argv[1])); M={'US100','US500','GOLD','SILVER','WTI','BRENT'}
g=lambda s:'six' if s in M else 'fx' if (len(s)==6 and s[3:] in('USD','JPY','CHF','CAD')) else 'share'
N=defaultdict(lambda:[0,0,0.]); O=defaultdict(lambda:[0,0,0.])
for t in T:
    for k in ((t[2],g(t[1])),('all',g(t[1])),('all','everything')): a=N[k]; a[0]+=1; a[1]+=t[6]!='loss'; a[2]+=t[7]
for ses,d in old.items():
    if ses=='rules': continue
    for s,v in d.items():
        for side in('buy','sell'):
            for k in ((ses,g(s)),('all',g(s)),('all','everything')): a=O[k]; x=v[side]; a[0]+=x['wins']+x['losses']; a[1]+=x['wins']; a[2]+=x['r']
for k in sorted(N): print(*k,*[f'{a[0]:7d} won {a[1]/a[0]:.1%} {a[2]/a[0]:+.4f}R' for a in (O[k],N[k])],sep=' | ')
F='AAPL,ABT,AMD,AMZN,AXP,BABA,C,COP,CRM,CVX,DIS,GE,GOOG,HD,JNJ,JPM,KMB,MA,MRK,MS,MSFT,NEM,NOW,NVDA,ORCL,PEP,PG,PLTR,SPCX,TSLA,UNH,UPS,V,WMT,XOM'.split(',')
for n,f in (('fx to Aug 2025',lambda t:t[0]=='fxcm'),('fx since',lambda t:g(t[1])=='fx' and t[0]!='fxcm'),('first 35',lambda t:t[1] in F),('other shares',lambda t:g(t[1])=='share' and t[1] not in F)):
    q=[t[7] for t in T if f(t)]; print(n,len(q),round(sum(q)/len(q),4))
L=sorted(t[7] for t in T if t[6]=='loss'); print('losses',len(L),'average',sum(L)/len(L),'worse than 2R',sum(x<-2 for x in L)/len(T),'worst',L[:3])
