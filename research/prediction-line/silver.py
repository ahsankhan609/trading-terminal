from markets import *
W,lo3,hi3=walk("metals"); r=np.flatnonzero((z["metals_symbol"]==1)&(z["metals_day"]>=np.datetime64("2013-01-01"))); d=z["metals_day"][r]; C=z["metals/SILVER/close"]; D=z["metals/SILVER/day"]
c=C[np.searchsorted(D,d)]; T=np.clip((W[r].mean((1,2))-.5)/.1,-1,1); s=fast(c,lo3[r].mean(1),hi3[r].mean(1),T); g=pnl(s,c,5e-4)
m=c[1:]/c[:-1]-1; y=d[1:].astype("datetime64[Y]").astype(int)+1970
print("biggest silver days",[(str(d[1:][i]),f"{m[i]:+.1%}",f"{g[i]:+.1%}") for i in np.argsort(-abs(m))[:8]])
i=np.flatnonzero(y==2022); print("2022 days",len(i),"max move",f"{abs(m[i]).max():.1%}","gold same-day corr",end=" ")
G=z["metals/GOLD/close"]; GD=z["metals/GOLD/day"]; q=np.interp(d.astype(int),GD.astype(int),G); gm=q[1:]/q[:-1]-1
for a in range(2019,2027): print(a,round(np.corrcoef(m[y==a],gm[y==a])[0,1],2),end=" ")
at=np.r_[0,np.flatnonzero(np.diff(s))+1,len(s)-1]; print("\n2022 trades"," ".join(f"{str(d[a])[5:]}:{s[a]*(c[b]/c[a]-1):+.0%}" for a,b in zip(at,at[1:]) if str(d[a])[:4]=="2022"))
for n in(1,3,5): k=np.argsort(-g)[:n]; print("without best",n,"days",f"{np.prod(1+np.delete(g,k))**(1/14)-1:.1%}")
# signal traded one close later: a real trend survives, an artefact of one bad close does not
s1=np.r_[s[0],s[:-1]]; print("entered one day later",f"{np.prod(1+pnl(s1,c,5e-4))**(1/14)-1:.1%}")
g0=np.flatnonzero(z["metals_symbol"]==0); 
