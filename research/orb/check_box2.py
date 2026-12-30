import json, numpy as np
from engine import *
off=daily()
def yb(folder,s,lo,hi):
    a=json.load(open(HERE/folder/f'{s}.json')); q=a['indicators']['quote'][0]; d={}
    for t,h,l in zip(a['timestamp'],q['high'],q['low']):
        z=dt.datetime.fromtimestamp(t,NY)
        if h and lo<=z.hour*60+z.minute<hi: d.setdefault(str(z.date()),[]).append((h,l))
    return d
rows=[]
for f in sorted((HERE/'px').glob('*.npz')):
    s=f.stem.split('.')[0]
    if not (HERE/'yf'/f'{s}.json').exists() or not (HERE/'yh'/f'{s}.json').exists(): continue
    full=yb('yf',s,570,600); hour=yb('yh',s,570,571); o=off[s]; x,m,days,_=load(f.stem,o)
    for d,a,b in days:
        if len(full.get(d,[]))==6 and d in hour and d in o and m[a]==575 and b-a>70:
            g=x[a:b]; mm=m[a:b]; H0,L0=g[mm<600,2].max(),g[mm<600,3].min(); H1,L1=g[mm<630,2].max(),g[mm<630,3].min(); H2,L2=g[:,2].max(),g[:,3].min()
            rows.append((max(k[0] for k in full[d]),min(k[1] for k in full[d]),H0,L0,H1,L1,H2,L2,*o[d][:3],*hour[d][0]))
r=np.array(rows).T; H,L,H0,L0,H1,L1,H2,L2,O,DH,DL,HH,HL=r; R=H-L; print(len(H),'days')
def say(n,h,l): e=np.maximum(abs(h-H),abs(l-L))/R; print(f'{n:34s} off >10%: {100*(e>.1).mean():5.1f}%  >25%: {100*(e>.25).mean():5.1f}%  median {100*np.median(e):.1f}%')
say('as is',H0,L0); a,b=np.maximum(H0,O),np.minimum(L0,O); say('+ official open',a,b)
for t in (.0005,.001,.002): say(f'+ day high/low, margin {t}',np.where(DH>H2*(1+t),DH,a),np.where(DL<L2*(1-t),DL,b))
for t in (.0005,.001,.002): say(f'+ first hour, margin {t}',np.where(HH>H1*(1+t),HH,a),np.where(HL<L1*(1-t),HL,b))
print('bias of bid against Yahoo over the day, in 0.01%:',np.round(1e4*np.median(DH/H2-1),1),np.round(1e4*np.median(DL/L2-1),1))
