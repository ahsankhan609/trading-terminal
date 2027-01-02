"""What the nights of shares bring: trades_before_night.pkl (all closed at 16:00) against trades.pkl."""
import pickle,pathlib,numpy as np
from collections import Counter
H=pathlib.Path(__file__).parent; L=lambda f:pickle.loads((H/f).read_bytes())
b,a=L('trades_before_night.pkl')['trades'],L('trades.pkl')['trades']; PAIR='EURUSD GBPUSD AUDUSD USDCHF USDCAD EURJPY GBPJPY AUDJPY CHFJPY CADJPY US100 US500 GOLD SILVER WTI BRENT'.split()
K=lambda t:(t[1],t[2],t[3],t[4]); B={K(t):t for t in b}; A={K(t):t for t in a}
print('others unchanged',{k:v for k,v in B.items() if k[0] in PAIR}=={k:v for k,v in A.items() if k[0] in PAIR}); print('all after',len(a),np.mean([t[7] for t in a]),np.mean([t[6]!='loss' for t in a]))
S=[k for k in B if k[0] not in PAIR]; print('shares before',len(S),'after',sum(k[0] not in PAIR for k in A),'not closed in the data after',len([k for k in S if k not in A]))
def show(n,T):
    r=np.array([t[7] for t in T]); print(f"{n:42s}{len(T):7d} won {np.mean([t[6]!='loss' for t in T]):.1%} avg {r.mean():+.4f} sum {r.sum():+.0f} worst {r.min():.1f} best {r.max():+.1f} <-2R {(r<-2).sum()} >3R {(r>3).sum()}")
show('shares, all closed at 16:00',[B[k] for k in S]); show('shares, the new rule',[A[k] for k in A if k[0] not in PAIR])
M=[k for k in S if k in A and A[k][9]!=B[k][9]]; show('kept over a night: new',[A[k] for k in M]); show('the same, closed at 16:00',[B[k] for k in M])
Mset=set(M); same=[k for k in S if k in A and k not in Mset]; print('the others equal',all(A[k][7]==B[k][7] for k in same))
d=np.array([A[k][7]-B[k][7] for k in M]); print('better by the night',(d>0).mean(),'mean when better',d[d>0].mean(),'mean when worse',d[d<0].mean(),'total',d.sum(),'+-',d.std()/len(d)**.5)
print('over 1R better',(d>1).sum(),'over 1R worse',(d<-1).sum(),'| nights median',np.median([(A[k][9]-B[k][9]).days for k in M]))
for side,n in ((1,'buys'),(-1,'sells')): x=np.array([A[k][7]-B[k][7] for k in M if A[k][5]==side]); print(n,len(x),x.mean())
for w in (1,-1):
    p=[k for k in M if (B[k][7]>0)==(w>0)]; show('floating '+('profit' if w>0 else 'loss')+' at 16:00: new',[A[k] for k in p]); show('   closed at 16:00',[B[k] for k in p])
print(Counter(A[k][18] for k in M)); em=[k for k in M if A[k][18]=='emergency']; e=np.array([A[k][7] for k in em]); print('emergency exits after a night',len(e),'avg',e.mean(),'worse than -1.6R',(e<-1.6).sum())
days=sorted({k[2] for k in M}); 
for y in sorted({d.year for d in days}): x=[A[k][7]-B[k][7] for k in M if k[2].year==y]; print(y,len(x),f'{np.mean(x):+.3f}')
