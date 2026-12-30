from engine import *
def bars(*r): return np.array([[0,*k,0,0.] for k in r],float)
# entry 100 on candle 0; stop 98 for a buy: 1R=102, 1.5R=103
B=(100,100,100,100); f=lambda rows,side=1,stop=98,be=True: play(bars(B,*rows),0,side,stop,1.5,be,len(rows)+1)[:3]
def ok(n,g,w): assert g==w,(n,g,w); print('PASS',n)
ok('target',f([(100,103.5,99,103)]),(1,103,'tp'))
ok('stop',f([(100,101,97,98)]),(1,98,'sl'))
ok('both in one candle: stop',f([(100,104,97,99)]),(1,98,'sl'))
ok('gap through the stop',f([(96,97,95,96)]),(1,96,'sl'))
ok('gap over the target',f([(105,106,104,105)]),(1,105,'tp'))
ok('1R, then back to entry',f([(100,102.5,100,102),(102,102,99,100)]),(2,100,'be'))
ok('1R, then target',f([(100,102.5,100,102),(102,104,101,103)]),(2,103,'tp'))
ok('1R and closed below entry',f([(100,102.5,99,99.5)]),(1,100,'be'))
ok('no move of the stop',f([(100,102.5,100,102),(102,102,99,100),(100,100,97,97)],be=False),(3,98,'sl'))
ok('sell target',f([(100,100.5,96.5,97)],-1,102),(1,97,'tp'))
ok('sell stop',f([(100,102.1,99,101)],-1,102),(1,102,'sl'))
ok('never ends',f([(100,101,99,100.5)]),(1,100.5,'end'))
r=play(np.array([[0,100,100,100,100,0,.1],[0,100,101.95,99,101,0,.1]]),0,-1,102,1.5,True,2); assert r[2]=='sl'; print('PASS a sell is stopped by the ask price')
