from pathlib import Path
import sys, numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from macro_terminal.study_backtest import Target, logistic_years, trees_year, of_year
from macro_terminal.study_facts import Table
from macro_terminal.study_learn import FACTS
from macro_terminal.study_models import BOTH, TREES
h=int(sys.argv[1]); z=np.load("ic.npz"); t=Table(z["symbol"],list(z["symbols"]),z["day"],z["facts"],z["moves"],z["others"],z["sizes"],FACTS["metals"])
g=Target(h,False); L=logistic_years(t,g,2026); out=np.full((len(t.day),3,3),np.nan)
K=("chance","low","high")
for i,k in enumerate(K): out[:,0,i]=L[k]
for y in range(2023,2027):
    now=of_year(t,y)[1]; r=trees_year(t,g,y,L["told"],threads=2)
    for m,n in((1,BOTH),(2,TREES)):
        for i,k in enumerate(K): out[now,m,i]=getattr(r[n],k)
np.savez_compressed(f"walk_ic{h}.npz",out=out); print(h,"done")
