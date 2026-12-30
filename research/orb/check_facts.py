"""Facts of some signals once more, from the official daily prices of Yahoo instead of our candles."""
import numpy as np
from engine import *
F=['trend20','trend50','gap','box','first','vol','minute','beyond','strong','quiet','spread','index','side','no','gapsize']
z=np.load('facts_shares.npz'); rng=np.random.default_rng(3)
for s in ('NVDA.NAS','AAPL.NAS','COST.NAS'):
    d=daily(s.split('.')[0]); D=sorted(d); w=np.flatnonzero(z['s']==s); x=z['x'][w]; day=z['day'][w]; same={k:[] for k in ('trend20','trend50','gap')}; g=[]
    for f,t in zip(x,day):
        if t not in d: continue
        q=D.index(t)
        if q<50: continue
        side=f[12]; pc=d[D[q-1]][3]; C=[d[k][3] for k in D[q-50:q]]
        tr=np.mean([max(d[D[i]][1],d[D[i-1]][3])-min(d[D[i]][2],d[D[i-1]][3]) for i in range(q-14,q)])
        same['trend20'].append((side*(pc-np.mean(C[-20:]))>0)==(f[0]>0)); same['trend50'].append((side*(pc-np.mean(C))>0)==(f[1]>0)); same['gap'].append((side*(d[t][0]-pc)>0)==(f[2]>0)); g.append((abs(d[t][0]-pc)/tr,f[14]))
    g=np.array(g); print(s,len(g),{k:f'{100*np.mean(v):.0f}% same' for k,v in same.items()},'gap size, correlation',np.corrcoef(g.T)[0,1].round(3),'big gap same',f'{100*np.mean((g[:,0]>=.5)==(g[:,1]>=.5)):.0f}%')
w=(z['s']=='NVDA.NAS')&(z['day']=='2026-12-16'); print('NVDA 16 Dec',[dict(zip(F,np.round(v,2).tolist())) for v in z['x'][w][:1]])
