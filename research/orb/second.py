"""First and second entries of the user's rules."""
import pickle
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from engine import *
def one(f):
    d=defaultdict(dict); out=[]
    for t in pickle.load(open(f,'rb'))['trades']['yours']: d[t.day][t.no]=t
    for day,q in d.items():
        if 1 in q and 2 in q and q[2].why!='open': a,b=q[1],q[2]; out.append((day,a.j>b.i,a.side==b.side,b.r,kind(b)=='win',kind(b)=='be'))
    return out,len(d)
if __name__=='__main__':
    with ProcessPoolExecutor(5) as p: R=list(p.map(one,sorted((HERE/'out').glob('*.pkl')),chunksize=4))
    x=[z for r,_ in R for z in r]; print('days with a trade',sum(n for _,n in R),'with a second',len(x)); op=np.array([z[1] for z in x]); sm=np.array([z[2] for z in x]); r=np.array([z[3] for z in x]); w=np.array([z[4] for z in x]); b=np.array([z[5] for z in x]); late=np.array([z[0]>='2025-07-01' for z in x])
    print('first still open at the second entry',round(100*op.mean(),1),'%')
    for n,q in (('same direction',sm),('opposite direction',~sm)): print(n,q.sum(),'win',round(100*w[q].sum()/(~b[q]).sum(),1),'avg to Jun 2025',r[q&~late].mean().round(3),'since',r[q&late].mean().round(3),'| first still open',round(100*op[q].mean(),1),'%')
