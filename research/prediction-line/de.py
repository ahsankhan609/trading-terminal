import numpy as np
z=np.load("dump2.npz"); names=list(z["index_symbols"]); W=np.stack([np.load(f"walk{h}.npz")["out"][:,:,0] for h in(1,2,3)],1)
bad={}
for k,v in zip(z["st_key"],z["st"]):
    a,s,d,h,m=k.split("/")
    if a!="index": continue
    r=np.flatnonzero((z["index_symbol"]==names.index(s))&(z["index_day"]==np.datetime64(d)))[0]; e=abs(W[r,int(h)-1,int(m)-1]-v)
    if e>1e-6: bad.setdefault(d,[]).append(e)
print(len(bad),"days differ of",len({k.split('/')[2] for k in z['st_key'] if k.startswith('index')})); [print(d,len(v),round(max(v),4)) for d,v in sorted(bad.items())]
