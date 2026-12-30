"""Chooses filters as rules.md says, on shares to June 2025, then tests them once on the rest."""
import json, numpy as np, lightgbm as lgb
F=['trend20','trend50','gap','box','first','vol','minute','beyond','strong','quiet','spread','index','side','no','gapsize']
def read(k): z=np.load(f'facts_{k}.npz'); return {q:z[q] for q in z.files}
S,A,B=read('shares'),read('m5'),read('m15'); CUT='2025-07-01'
col=lambda d,n:d['x'][:,F.index(n)]
RULES={ # number, name, rule
 'trend20':(1,'With the 20-day trend',lambda d:col(d,'trend20')>0),'trend50':(1,'With the 50-day trend',lambda d:col(d,'trend50')>0),
 'withgap':(2,'With the opening gap',lambda d:col(d,'gap')>0),'againstgap':(2,'Against the opening gap',lambda d:col(d,'gap')<0),
 'biggap':(3,'Big gap, any direction',lambda d:col(d,'gapsize')>=.5),'biggapwith':(3,'Big gap, in its direction',lambda d:col(d,'gap')>=.5),
 'small':(4,'Small box',lambda d:col(d,'box')<=.35),'large':(4,'Big box',lambda d:col(d,'box')>=.6),
 'first':(5,'First 30 minutes went the same way',lambda d:col(d,'first')>0),'vol':(6,'High opening volume',lambda d:col(d,'vol')>=1.2),
 'early':(7,'Signal until 10:30',lambda d:col(d,'minute')<=630),'late':(7,'Signal after 11:00',lambda d:col(d,'minute')>660),
 'beyond':(8,"Beyond the day before's high or low",lambda d:col(d,'beyond')>0),'strong':(9,'Strong breakout candle',lambda d:col(d,'strong')>=.1),
 'quiet':(10,'Quiet day before',lambda d:col(d,'quiet')<=.7),'cheap':(11,'Cheap: spread at most 3% of the risk',lambda d:col(d,'spread')<=.03),
 'index':(12,'S&P 500 goes the same way',lambda d:col(d,'index')>0),'index3':(12,'S&P 500 goes the same way by 0.3%',lambda d:col(d,'index')>=.3)}
def st(d,q):
    r=d['r'][q]
    if len(r)<30: return None
    w=np.unique(d['week'][q],return_inverse=True)[1]; v=np.bincount(w,r); k=np.bincount(d['k'][q],minlength=3); c=np.cumsum(r)
    return dict(n=int(len(r)),win=float(100*k[0]/max(1,k[0]+k[1])),be=float(100*k[2]/len(r)),avg=float(r.mean()),t=float(v.mean()/(v.std(ddof=1)/len(v)**.5)),pf=float(r[r>0].sum()/-r[r<0].sum()))
def better(d,q,base):
    """t over weeks of kept minus dropped."""
    a,b=base&q,base&~q; U=np.unique(d['week'][base]); g=lambda m:(np.bincount(np.searchsorted(U,d['week'][m]),d['r'][m],len(U)),np.bincount(np.searchsorted(U,d['week'][m]),minlength=len(U)))
    (ra,na),(rb,nb)=g(a),g(b); ma,mb=ra.sum()/na.sum(),rb.sum()/nb.sum(); e=(ra-ma*na)/na.sum()-(rb-mb*nb)/nb.sum(); return (ma-mb)/(e@e)**.5
f=lambda z:f"{z['n']:>7d}{z['win']:6.1f}%{z['avg']:+7.3f}{z['t']:+5.1f}{z['pf']:5.2f}" if z else ' '*30
old,new=S['day']<CUT,S['day']>=CUT; print('CHOICE, shares to June 2025: kept n, win, avg R, t, profit factor | share kept | better than dropped, t'); print(f"{'No filter':42s}",f(st(S,old)))
score={}
for k,(num,name,q) in RULES.items():
    m=q(S); part=(old&m).sum()/old.sum(); t=better(S,m,old); score[k]=t; print(f'{name:42s}',f(st(S,old&m)),f'| {100*part:3.0f}% | {t:+.1f}'); score[k]=t if part>=.1 else -9
won=[]; 
for k in sorted(score,key=lambda k:-score[k]):
    if score[k]>3 and RULES[k][0] not in [RULES[j][0] for j in won] and len(won)<3: won.append(k)
print('chosen:',[RULES[k][1] for k in won])
sets={'all three':won,**{RULES[k][1]:[k] for k in won}}
M=lgb.train(dict(objective='regression',learning_rate=.03,num_leaves=15,min_child_samples=1000,subsample=.7,subsample_freq=1,colsample_bytree=.7,seed=1,verbose=-1,num_threads=5),lgb.Dataset(S['x'][old],np.clip(S['r'][old],-3,3)),200)
print('model leans on:',sorted(zip((M.feature_importance('gain')/M.feature_importance('gain').sum()).round(2).tolist(),F),reverse=True)[:6])
out={}
print('\nTEST, once: shares since July 2025 | six markets, 5m | six markets, 15m since 2023')
def line(name,g):
    q=[g(d) for d in (S,A,B)]; z=[st(S,new&q[0]),st(A,q[1]),st(B,q[2])]; out[name]=dict(old=st(S,old&q[0]),test=z,better=None if q[0].all() else float(better(S,q[0],new))); print(f'{name:42s}',' | '.join(map(f,z)),'' if q[0].all() else f"| {out[name]['better']:+.1f}")
line('No filter',lambda d:np.ones(len(d['r']),bool))
if won:
    if len(won)>1: line('Together: '+' + '.join(RULES[k][1] for k in won),lambda d:np.logical_and.reduce([RULES[k][2](d) for k in won]))
    for k in won: line(RULES[k][1],RULES[k][2])
def top(d):
    p=M.predict(d['x']); w=new if d is S else np.ones(len(p),bool); return p>=np.quantile(p[w],.8)
line('Model, best fifth of the signals',top)
print('\nTo look at only, not chosen from: every filter in the test period of the shares')
for k,(num,name,q) in RULES.items(): z=st(S,new&q(S)); print(f'{name:42s}',f(z),f'| {better(S,q(S),new):+.1f}')
json.dump(dict(chosen=won,test=out),open('filters.json','w'))
