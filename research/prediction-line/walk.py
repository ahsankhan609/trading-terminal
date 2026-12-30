from pathlib import Path
import sys, time, numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from macro_terminal.study_backtest import Target, logistic_years, trees_year, of_year
from macro_terminal.study_facts import Table
from macro_terminal.study_learn import FACTS
from macro_terminal.study_models import BOTH, TREES
h=int(sys.argv[1]); z=np.load("dump.npz"); t0=time.time()
t=Table(z["symbol"],list(z["symbols"]),z["day"],z["facts"],z["moves"],z["others"],z["sizes"],FACTS["index"])
g=Target(h,False); L=logistic_years(t,g,2026); n=len(t.day)
out=np.full((n,3,3),np.nan,np.float32)
for i,k in enumerate(("chance","low","high")): out[:,0,i]=L[k]
print(h,"logistic",round(time.time()-t0),flush=True)
for y in range(2013,2027):
    _,now=of_year(t,y)
    r=trees_year(t,g,y,L["told"],threads=2)
    for m,name in ((1,BOTH),(2,TREES)):
        for i,k in enumerate(("chance","low","high")): out[now,m,i]=getattr(r[name],k)
    print(h,y,round(time.time()-t0),flush=True)
np.savez_compressed(f"walk{h}.npz",out=out)
