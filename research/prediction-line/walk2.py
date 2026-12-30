import sys, time, psutil, numpy as np
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from macro_terminal.study_backtest import Target, logistic_years, of_year
from macro_terminal.study_facts import Table
from macro_terminal.study_learn import FACTS
from macro_terminal.study_models import Trees
psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
kind,h=sys.argv[1],int(sys.argv[2]); z=np.load("dump2.npz"); t0=time.time()
g=lambda k:z[f"{kind}_{k}"]
t=Table(g("symbol"),list(g("symbols")),g("day"),g("facts"),g("moves"),g("others"),g("sizes"),FACTS[kind])
del z; goal=Target(h,False); L=logistic_years(t,goal,2026); told=L["told"]; move=goal.of(t); col=h-1; T=Trees(2)
print(kind,h,"logistic",round(time.time()-t0),flush=True)
np.savez_compressed(f"w2_{kind}_{h}_logistic.npz",chance=L["chance"],low=L["low"],high=L["high"])
for y in range(2013,2027):
    f=Path(f"w2_{kind}_{h}_{y}.npz")
    if f.exists(): continue
    before,now=of_year(t,y)
    if not now.any(): continue
    before=before&~np.isnan(move)&~np.isnan(told[:,0]); out={}
    for name in ("both","trees"):
        x=np.column_stack([t.facts,told]) if name=="both" else t.facts
        a,b=x[before],x[now]
        out[name+"_chance"]=T.chance(T.learn(a,move[before]>0),b).chance
        if h==3: _,out[name+"_low"],out[name+"_high"]=T.range(T.learn_size(a,t.sizes[before,col],move[before],t.day[before]),b)  # only the 3-day range is used
    np.savez_compressed(f,**out); print(kind,h,y,round(time.time()-t0),flush=True)
