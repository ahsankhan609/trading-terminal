from markets import *
W,_,_=walk("share"); N=list(z["share_symbols"]); row={(N[p],str(d)):i for i,(p,d) in enumerate(zip(z["share_symbol"],z["share_day"])) if d>=np.datetime64("2025-01-01") and N[p] in("AAPL","NVDA")}
a=[];b=[];k=[]
for q,v in zip(z["st_key"],z["st"]):
    f,s,d,h,m=q.split("/")
    if f=="share": a.append(W[row[s,d],int(h)-1,int(m)-1]); b.append(v); k.append((d[:4],m,h))
a,b,k=np.array(a),np.array(b),np.array(k); e=abs(a-b)
print("mean diff",e.mean().round(4),"median",np.median(e).round(4),">0.02:",(e>.02).mean().round(3),"corr",np.corrcoef(a,b)[0,1].round(3),"same side",((a>.5)==(b>.5)).mean().round(3))
for y in("2025","2026"):
    for m in"123": i=(k[:,0]==y)&(k[:,1]==m); print(y,"model",m,"mean",e[i].mean().round(4),"max",e[i].max().round(3),"corr",np.corrcoef(a[i],b[i])[0,1].round(3))
