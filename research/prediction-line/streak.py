from line import *
from pathlib import Path
import sys
z=np.load("dump.npz"); A=[]
for x in("USTEC","US500"):
    q=np.load(f"line_{x}.npz"); c=z[x+"_close"][q["at"]]; s,_,_,f=guard(c,q["lo"],q["hi"],q["tilt"]); b=np.flatnonzero(f&(s==1)); e=np.flatnonzero(f&(s==-1)); e=[e[e>i][0] for i in b if (e>i).any()]; g=np.array([c[j]/c[i]-1-2e-4 for i,j in zip(b,e)])
    run=0; R=[]
    for v in g: R.append(run); run=run+1 if v<=0 else 0
    R=np.array(R); print(x,len(g),f"won {(g>0).mean():.3f} win {g[g>0].mean():.4f} loss {g[g<=0].mean():.4f} streak now {run} longest {max(R.max(),run)}", "| after 3+ losses: n",(R>=3).sum(),f"won {(g[R>=3]>0).mean():.0%} avg {g[R>=3].mean():+.2%}; else won {(g[R<3]>0).mean():.0%} avg {g[R<3].mean():+.2%}")
