# 測定した位置 → なめらかな経路＋高さ（床の候補から前後のつながりで選ぶ）
import json,math,sys,numpy as np
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/'skills/gta-rp-3d-replay/scripts'))
from roads import even,steady
g=np.load(HERE.parents[3]/'maps/los-santos/navgrid.npz'); GX0,GX1,GY0,GY1,GC,GW=g['meta']; GW=int(GW); K=g['k']; F=g['f']; H=np.load(HERE/'map/ground.npy')
U=np.load(HERE/'map/under.npz'); UP=U['P']; UZ=U['zone']
def ground(x,y):
    fi=min(max((x+2300)/12,0),H.shape[1]-1.001); fj=min(max((600-y)/12,0),H.shape[0]-1.001); i,j=int(fi),int(fj); u,v=fi-i,fj-j
    return (H[j,i]*(1-u)+H[j,i+1]*u)*(1-v)+(H[j+1,i]*(1-u)+H[j+1,i+1]*u)*v
DX,DY=3.1,-3.0   # ../map.js の fit と同じずれ
BR=(-300,335,-660,-430)   # 銀行のまわり（大穴・高速穴・立体交差）x0,x1,y0,y1。橋の上と下に道が重なる。階は画面で確かめてあるので、車の高さの選び方を変えない
UD=(-90,-30,-580,-512)   # 高速穴。下を高速道路(31m)、上を橋(39m)が通る。どちらが地面とも言えないので、前後のつながりだけで選ぶ
def under(x,y): return UD[0]<x<UD[1] and UD[2]<y<UD[3]
def bridge(x,y): return BR[0]<x<BR[1] and BR[2]<y<BR[3]
def _roofs():
    import re,zlib,base64
    s=open(HERE.parents[3]/'maps/los-santos/roofs.js').read(); w,h,c,x0,y1=(float(re.search(rf'\b{k}: (-?[\d.]+)',s)[1]) for k in('W','H','C','X0','Y1'))
    return np.cumsum(np.frombuffer(zlib.decompress(base64.b64decode(re.search(r'b64: "([^"]+)"',s)[1]),-15),'<i2').reshape(int(h),int(w)).astype(int),1)/2-20,c,x0,y1
RF,RC,RX,RY=_roofs()
def roof(x,y):   # その地点の建物の屋根の高さ。建物がなければ None
    i,j=int((x-DX-RX)/RC),int((RY-y+DY)/RC); v=float(RF[j,i]) if 0<=i<RF.shape[1] and 0<=j<RF.shape[0] else -20
    return v if v>-19.4 else None
def floors(x,y,r=1):
    o={}
    for dj in range(-r,r+1):
        for di in range(-r,r+1):
            i=int((x-GX0)/GC)+di; j=int((y-GY0)/GC)+dj; b=(j*GW+i)*1024; a,c=np.searchsorted(K,(b,b+1024))
            for k,f in zip(K[a:c],F[a:c]):
                z=(k-b-100)/2+.25; w=abs(di)+abs(dj)
                if z not in o or o[z][0]>w: o[z]=(w,int(f))
    zs=sorted(o); out=[]
    for z in zs:
        if out and z-out[-1][-1][0]<1.3: out[-1].append((z,*o[z]))
        else: out.append([(z,*o[z])])
    return [(min(c,key=lambda q:(q[1],q[0]))[0],min(q[1] for q in c),c[0][2]) for c in out]
def ufloors(x,y):   # 地下の床だけ
    d=np.hypot(UP[:,0]-x,UP[:,1]-y); r=max(3.5,float(d.min())+2.5); m=d<r; o=[]
    for z,q in sorted(zip(UP[m][:,2].tolist(),d[m].tolist())):
        if o and z-o[-1][-1][0]<1.3: o[-1].append((z,q))
        else: o.append([(z,q)])
    return [(min(c,key=lambda q:q[1])[0],min(q[1] for q in c),2) for c in o]
def heights(P,hint=(),und=()):
    """P=[(t,x,y,kind)] → z。hint=[(t0,t1,z)]"""
    C=[]
    for t,x,y,kd in P:
        G=ground(x,y)
        if any(a<=t<=b for a,b in und):
            f=ufloors(x,y); c=[(z,.12*min(w,30)) for z,w,_ in f]; C.append([(q,k+sum(abs(q-z)*2 for a,b,z in hint if a<=t<=b)) for q,k in c]); continue
        f=[q for q in (floors(x-DX,y-DY) if kd in('car','bike') and not bridge(x,y) else floors(x,y)) if q[0]<150]
        c=[(z,.5*w+(.0 if abs(z-G)<3 or kd in('car','bike') and under(x,y) and z<G else .6)) for z,w,_ in f] or [(G,3)]
        if kd in('foot','lying') and -84<x<-38 and -558<y<-518: c=[q for q in c if q[0]<36] or c   # 高速側の出入口は橋の下(橋の上の床を選ばない)
        for a,b,z in hint:
            if a<=t<=b: c=[(q,k+abs(q-z)*2) for q,k in c]
        if kd in('car','bike') and not bridge(x,y) and not any(a<=t<=b for a,b,z in hint): rf=roof(x,y); c=[(q,k+(6 if rf is not None and q>G+3 and q>rf-12 else 0)) for q,k in c]   # 建物の屋根には乗らない(橋の路面は残す)
        C.append(c)
    car=P[0][3] in('car','bike')
    if car: C=steady(P,C,hold=[bridge(*p[1:3]) or any(a<=p[0]<=b for a,b in und) or any(a<=p[0]<=b for a,b,z in hint) for p in P])
    cost=[np.array([k for _,k in C[0]])]; back=[]
    for n in range(1,len(P)):
        d=math.hypot(P[n][1]-P[n-1][1],P[n][2]-P[n-1][2]); a=np.array([z for z,_ in C[n-1]]); b=np.array([z for z,_ in C[n]])
        tr=np.maximum(0,abs(b[:,None]-a[None])-(.15 if car and not bridge(*P[n][1:3]) and not bridge(*P[n-1][1:3]) else .22)*d-.6)*1.5+cost[-1][None]; k=tr.argmin(1); back.append(k); cost.append(tr.min(1)+np.array([q for _,q in C[n]]))
    k=int(cost[-1].argmin()); o=[k]
    for b in back[::-1]: k=int(b[k]); o.append(k)
    return [C[n][q][0] for n,q in enumerate(o[::-1])]
SG={'foot':(3,1.2),'car':(5,4.5),'bike':(5,5),'heli':(12,7),'lying':(2,.05)}
def smooth(ob,t0,t1,acc,dt=1.0,still=0):   # still = 点の間が空いたとき、平均がこの速さ(m/秒)より遅ければ直線でつなぐ（行き過ぎて大きくふくらむのを防ぐ）
    ts=sorted({o[0] for o in ob}|set(np.round(np.arange(t0,t1+.01,dt),1).tolist())); O={}
    for o in ob: O.setdefault(o[0],[]).append(o)
    def run():
        n=len(ts); X=np.zeros((n,4)); P=np.zeros((n,4,4)); Xp=X.copy(); Pp=P.copy(); f=next(O[t][0] for t in ts if t in O and O[t]); x=np.array([f[1],f[2],0,0.]); C=np.diag([1e4,1e4,400,400.])
        for i,t in enumerate(ts):
            if i:
                h=t-ts[i-1]; q=acc*acc; A=np.eye(4); A[0,2]=A[1,3]=h; Q=np.zeros((4,4))
                for a in(0,1): Q[a,a],Q[a,a+2],Q[a+2,a],Q[a+2,a+2]=q*h**3/3,q*h*h/2,q*h*h/2,q*h
                x=A@x; C=A@C@A.T+Q
            Xp[i],Pp[i]=x,C
            for o in O.get(t,[]):
                S=C[:2,:2]+np.eye(2)*o[3]**2; G=C[:,:2]@np.linalg.inv(S); x=x+G@(np.array(o[1:3])-x[:2]); C=C-G@C[:2]
            X[i],P[i]=x,C
        for i in range(n-2,-1,-1):
            A=np.eye(4); A[0,2]=A[1,3]=ts[i+1]-ts[i]; G=P[i]@A.T@np.linalg.inv(Pp[i+1]); X[i]=X[i]+G@(X[i+1]-Xp[i+1]); P[i]=P[i]+G@(P[i+1]-Pp[i+1])@G.T
        return X,P
    for _ in range(4):
        X,P=run(); bad=[(t,o) for i,t in enumerate(ts) for o in O.get(t,[]) if o[3]>1 and math.hypot(o[1]-X[i,0],o[2]-X[i,1])>3*o[3]+(4 if acc<2 else 12)]
        if not bad or len(bad)>.4*sum(map(len,O.values())): break
        for t,o in bad: O[t].remove(o)
    used=[t for t in ts if O.get(t)]
    for u,v in zip(used,used[1:]):
        p,q=O[u][-1],O[v][0]
        if v-u>=8 and math.dist(p[1:3],q[1:3])<still*(v-u):
            for t in ts[ts.index(u)+2:ts.index(v)-1:2]: f=(t-u)/(v-u); O[t]=[(t,p[1]+(q[1]-p[1])*f,p[2]+(q[2]-p[2])*f,min(6,max(p[3],q[3])))]
    X,P=run()
    i0=ts.index(used[0]); i1=ts.index(used[-1])   # 測った点より外へは、流さずその場に置く
    c=lambda i,t: i0 if t<used[0]-2 else i1 if t>used[-1]+2 else i
    return [(t,X[c(i,t),0],X[c(i,t),1],math.sqrt(P[c(i,t),0,0]),min(abs(u-t) for u in used)) for i,t in enumerate(ts)]
def snap(x,y,z,maxd=14):   # 地下の床の外なら、いちばん近い床へ
    d=np.hypot(UP[:,0]-x,UP[:,1]-y)+np.abs(UP[:,2]-z)*.8; i=int(d.argmin()); h=math.hypot(UP[i,0]-x,UP[i,1]-y)
    return (x,y) if h<1.2 or h>maxd else (float(UP[i,0]),float(UP[i,1]))
def simplify(R,e=.45):
    if len(R)<3: return R
    keep=[0,len(R)-1]; st=[(0,len(R)-1)]
    while st:
        a,b=st.pop()
        if b-a<2: continue
        p,q=R[a],R[b]; best=0;bi=None
        for i in range(a+1,b):
            u=(R[i][0]-p[0])/(q[0]-p[0]); d=max(math.hypot(R[i][1]-p[1]-(q[1]-p[1])*u,R[i][2]-p[2]-(q[2]-p[2])*u),abs(R[i][3]-p[3]-(q[3]-p[3])*u)*.8,.8 if R[i][4]!=p[4] else 0)
            if d>best: best,bi=d,i
        if best>e: keep.append(bi); st+= [(a,bi),(bi,b)]
    return [R[i] for i in sorted(set(keep))]
FINE=json.load(open(HERE/'measured/fine.json'))   # 測り直した点。6つめの値が1で、古い測定の drop は当てない
def load(k):
    P=json.load(open(HERE/f'measured/{k}.json'))['P']; P={600+5*int(i):v for i,v in P.items()}; q=FINE.get(k)
    if q: P={t:v for t,v in P.items() if not any(a<=t<=b for a,b in q['win'])}|{float(t):[*v,1] for t,v in q['P'].items()}
    return dict(sorted(P.items()))
