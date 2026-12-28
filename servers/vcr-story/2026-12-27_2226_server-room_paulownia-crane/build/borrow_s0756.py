"""月島ごうさんの measured を作る。auto.py go を回すと上書きされるので、その後に python3 build/borrow_s0756.py。
中身：自分の点（施設の近くで一致度0.7以上のヘリの点）＋乗せていたアベレージさん・柊ツルギさんの点"""
import json, math
from pathlib import Path
B = str(Path(__file__).parent) + '/'
J=lambda f:json.load(open(B+f)); a=J('auto/s0756.json'); T0=a['t0']; s=lambda q:79200+sum(float(v)*60**(1-i) for i,v in enumerate(q.split(':')))
O={}
for i,v in a['P'].items():
    t=T0+5*int(i)
    if v[4]=='H' and v[0]>=0.7 and math.hypot(v[1]-2505,v[2]+360)<450 and (s('24:20')<=t<=s('33:35') or s('57:10')<=t<=s('57:26')): O[int(i)]=v
def take(k,p,q,mn=0.6,lag=0):
    m=J(f'measured/{k}.json'); L=sorted((m['t0']+5*int(i),v) for i,v in m['P'].items() if v[0]>=mn); n=0
    for i in range(700):
        t=T0+5*i
        if not s(p)<=t<=s(q): continue
        t-=lag
        for (t1,u),(t2,v) in zip(L,L[1:]):
            if t1<=t<=t2 and t2-t1<=11:
                f=(t-t1)/(t2-t1); O[i]=[min(u[0],v[0]),round(u[1]+f*(v[1]-u[1]),1),round(u[2]+f*(v[2]-u[2]),1),v[3],'H']; n+=1; break
    print(k,p,q,n)
take('s0879','33:47','48:45',0.6,-2.25); take('s0879','49:50','50:28',0.5,-2.25); take('s0056','58:06','58:16',0.6,-1.5); take('s1384','52:50','54:14',0.5,2.5)
json.dump({'t0':T0,'step':5.0,'P':{str(i):O[i] for i in sorted(O)}},open(B+'measured/s0756.json','w')); print(len(O))
