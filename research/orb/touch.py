"""The 3 ATR stop after 1.5R: ended by a touch (now), or only by a candle that closes beyond it. Written before the results."""
import trail
from trail import *
trail.RULES.clear(); trail.RULES.update({'a3':'Touch (now)','target':'Closed at 1.5R','k3':'Close beyond, 1R still by touch','n3':'Close beyond, 1R too'})
old=trail.exits
def exits(O,H,L,C,S,A,i,side,stop,q,rule):
    if rule[0] not in 'kn': return old(O,H,L,C,S,A,i,side,stop,q,rule)
    n=len(C); up=side>0; e=C[i]+(S[i] if up else 0); r=(e-stop)*side; half=run=None; best=0; soft=None
    better,worse=(max,min) if up else (min,max)
    for j in range(i+1,n):
        a=0 if up else S[j]; o,h,l,c=O[j]+a,H[j]+a,L[j]+a,C[j]+a; bad,good=(l,h) if up else (h,l); R=lambda p:(p-e)*side/r
        def end(p): return j,(R(p) if half is None else (half[1]+R(p))/2),half and half[0],run
        if not(run is not None and rule=='n3') and (bad-stop)*side<=0: return end(worse(o,stop))
        g=R(good); best=max(best,g)
        if half is None and g>=1-1e-9:
            half=(j,R(better(o,e+side*r))); stop=e
            if g<1.5-1e-9 and R(c)<=0: return end(e)
        if run is None and g>=1.5-1e-9:
            run=j
            if j>=q: return end(better(o,e+side*1.5*r))
            stop=soft=e+side*r
            if R(c)<=1: return end(stop if rule=='k3' else c)
        if run is not None:
            if j+1>=q or (c-soft)*side<=0: return end(c)
            soft=better(soft,e+side*best*r-side*3*A[j])
            if (c-soft)*side<=0: return end(c)
    return None
trail.exits=exits
if __name__=='__main__':
    import json
    syms=list(json.load(open(HERE/'../../backend/macro_terminal/orb_backtest.json'))['new-york'])
    with ProcessPoolExecutor(5) as p: R=dict(p.map(trail.one,syms))
    mk=[t for s in MARKETS for t in R[s]]
    show('Everything',[t for q in R.values() for t in q])
    for ses in SESSIONS: show(f'Six markets, {ses}',[t for t in mk if t[0]==ses])
    show('Gold, Asia',[t for t in R['GOLD'] if t[0]=='Asia']); show('Gold, London',[t for t in R['GOLD'] if t[0]=='London']); show('35 shares, New York',[t for s in R if s not in MARKETS for t in R[s]])
    a=np.array([t[3] for q in R.values() for t in q]); print('\ntrades where touch and close differ',(abs(a[:,2]-a[:,0])>1e-9).mean(),'close better',(a[:,2]>a[:,0]+1e-9).sum(),'worse',(a[:,2]<a[:,0]-1e-9).sum()); print('R below 0.5 after 1.5R, n3',((a[:,3]<.45)&(a[:,0]>.9)).sum())
