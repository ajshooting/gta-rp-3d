# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "scipy>=1.11"]
# ///
"""地下の通路と、地上の街を行き来する場面の、測定した点（<場面>/build/measured/*.json）と人ごとの指定（<場面>/build/spec.py）から、<場面>/tracks.js を作る（ユニオン銀行の地下で使った物）

  uv run solve_under.py <場面フォルダ> [人のid …]      人を指定すると、その人だけ作り直す（初めての1回は全員で）

ゲームに元からある地下（床データがある所）用。自作した部屋や階（銀行の中・船・施設の地下）は solve_tracks.py の room / deck で作る。
高さは画面に出ないので、床データの候補から、前後のつながりと画面で分かった高さ（z）で選ぶ。通路の外へ出た区間は、床の上の道のりでつなぎ直す（floor.py の Floor.reroute）。

spec.py に書く物（秒は、基準日の0時から。時刻は 'mm:ss'）:
  START, END   場面の開始と終了
  FLOOR        床データ（assets/maps/ からのパス。floor.py build で作る）
  FIT          地図の道路と床のずれ (x, y)。場面の map.js の fit と同じ
  FIX          表示ごとの、カメラ前後方向の癖
  LAYERS       橋の上と下に道が重なる範囲 (x0, x1, y0, y1)。階は画面で決めてあるものとし、車の高さの選び方を変えない
  UNDERPASS    下の道も上の橋も「地面」と言えない範囲。前後のつながりだけで選ぶ
  CROSS        地上の車を道に沿わせない範囲（平面の地図では、上と下のどちらの道か選べない）
  LOW          (x0, x1, y0, y1, 高さ) 歩いている人が、この高さより上の床（真上の橋など）を選ばない範囲
  S = { id: { … } }
    seg / drop / z / alt / note / fix / fixonly / with / at / jump / nogap  … solve_tracks.py と同じ考え方
    u      [(開始, 終了)]  地下にいる時間。地下の床だけから高さを選び、通路に寄せる
    rail   [(開始, 終了)]  線路の上を走る時間。地上の道に寄せない
    src    ほかの人の測定を使う / nofile  測定を使わない / notes・confs・modes  区間を分けずに、説明・確かさ・動きだけを付け替える
地面の高さと地下の床は、build/map/（ground.npy・under.npz）があればそれを、無ければ TERRAIN と FLOOR を使う。
"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, base64, importlib.util, json, math, os, re, sys, zlib
from collections import Counter
from pathlib import Path

import numpy as np

from floor import Floor
from roads import Roads, even, steady

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument("scene"); ap.add_argument("ids", nargs="*"); A_ = ap.parse_args()
HERE = Path(A_.scene).resolve() / "build"; MAPS = Path(__file__).resolve().parent.parent / "assets/maps"; CITY = MAPS / "los-santos"; OUT = HERE.parent / "tracks.js"; CACHE = HERE / "tracks.json"
_s = importlib.util.spec_from_file_location("spec", HERE / "spec.py"); spec = importlib.util.module_from_spec(_s); sys.path.insert(0, str(HERE)); _s.loader.exec_module(spec); S = spec.S; NONE = (1e9,) * 4
START, END, (DX, DY), BR, UD, TWO, LOW, FIX = spec.START, spec.END, getattr(spec, "FIT", (0, 0)), *(getattr(spec, k, NONE) for k in ("LAYERS", "UNDERPASS", "CROSS")), getattr(spec, "LOW", (*NONE, 0)), getattr(spec, "FIX", {"F": -3.5, "C": 4.5, "H": 0})
FL = Floor(str(MAPS / spec.FLOOR)); WAYS = MAPS / "flat/roads.js"; RD = Roads(WAYS if WAYS.exists() else CITY / "mapmask.js", DX, DY)  # 島全体の道（flat.py --roads）
g = np.load(CITY / "navgrid.npz"); GX0, GX1, GY0, GY1, GC, GW = g["meta"]; GW = int(GW); K = g["k"]; F = g["f"]


def grid(name):
    s = open(CITY / f"{name}.js").read(); w, h, c, x0, y1 = (float(re.search(rf"\b{k}: (-?[\d.]+)", s)[1]) for k in ("W", "H", "C", "X0", "Y1"))
    return np.cumsum(np.frombuffer(zlib.decompress(base64.b64decode(re.search(r'b64: "([^"]+)"', s)[1]), -15), "<i2").reshape(int(h), int(w)).astype(int), 1) / 2 - 20, c, x0, y1


H, HC, HX, HY = (np.load(HERE / "map/ground.npy"), 12, -2300, 600) if (HERE / "map/ground.npy").exists() else grid("terrain")
UP = np.load(HERE / "map/under.npz")["P"] if (HERE / "map/under.npz").exists() else FL.P[: FL.n0]; RF, RC, RX, RY = grid("roofs")


def ground(x,y):
    fi=min(max((x-HX)/HC,0),H.shape[1]-1.001); fj=min(max((HY-y)/HC,0),H.shape[0]-1.001); i,j=int(fi),int(fj); u,v=fi-i,fj-j
    return (H[j,i]*(1-u)+H[j,i+1]*u)*(1-v)+(H[j+1,i]*(1-u)+H[j+1,i+1]*u)*v
def under(x,y): return UD[0]<x<UD[1] and UD[2]<y<UD[3]
def bridge(x,y): return BR[0]<x<BR[1] and BR[2]<y<BR[3]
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
        if kd in('foot','lying') and LOW[0]<x<LOW[1] and LOW[2]<y<LOW[3]: c=[q for q in c if q[0]<LOW[4]] or c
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
FINE=json.load(open(HERE/'measured/fine.json')) if (HERE/'measured/fine.json').exists() else {}   # 測り直した点。6つめの値が1で、古い測定の drop は当てない
def load(k):
    P=json.load(open(HERE/f'measured/{k}.json'))['P']; P={START+5*int(i):v for i,v in P.items()}; q=FINE.get(k)
    if q: P={t:v for t,v in P.items() if not any(a<=t<=b for a,b in q['win'])}|{float(t):[*v,1] for t,v in q['P'].items()}
    return dict(sorted(P.items()))


KD={'F':'foot','C':'car','H':'heli'}
def T(s): return s if isinstance(s,(int,float)) else sum(float(v)*60**i for i,v in enumerate(reversed(s.split(':'))))
def fix(v):   # 徒歩・車の表示の、カメラ前後方向の癖（地下の床で検算した値）
    f=FIX[v[4]]; h=math.radians(v[3]); return v[1]+f*math.sin(h),v[2]+f*math.cos(h)
def along(ob,off,hand=()):   # 地上の車を、道を通る1本の道すじに当てはめる（roads.py の match）。地下・線路と、上下に道が重なる所は、測ったまま。hand = 手で書いた点の時刻（道に寄せるが、読み違いとして飛ばさない）
    two=lambda p:TWO[0]<p[1]<TWO[1] and TWO[2]<p[2]<TWO[3]; free=lambda p:not two(p) and not any(a-1<=p[0]<=b+1 for a,b in off); o=[]; run=[]; ends=(ob[0][0],ob[-1][0])
    def out():
        o.extend(RD.match([(*q[:3],5) if q[0] in hand and q[0] not in ends else q for q in run],hand) if len(run)>1 else run); run.clear()
    for p in ob:
        if free(p): run.append(p)
        else: out(); o.append(p)
    out(); return sorted(o)
def auto(P):
    ts=sorted(P); lab=[]
    for t in ts:
        c=Counter()
        for q in ts:
            if abs(q-t)<=12: c[P[q][4]]+=P[q][0]
        lab.append(KD[c.most_common(1)[0][0]])
    o=[]
    for t,l in zip(ts,lab):
        if o and o[-1][2]==l and t-o[-1][1]<=75: o[-1][1]=t
        else: o.append([t,t,l,{}])
    return o
def person(k,A=START,B=END):
    s=S.get(k,{}); src=s.get('src',k); P=load(src) if os.path.exists(HERE/f'measured/{src}.json') and not s.get('nofile') else {}
    P={t:v for t,v in P.items() if len(v)>5 and src==k or not any(T(a)<=t<=T(b) for a,b in s.get('drop',()))}
    over=[(T(a),T(b),m,dict(o[0]) if o else {}) for a,b,m,*o in s.get('seg',())]; seg=[]
    for a,b,m,o in auto(P):
        cut=[(a,b)]
        for c,d,*_ in over: cut=[q for p,r in cut for q in ((p,min(r,c)),(max(p,d),r)) if q[1]-q[0]>=0 and not(c<=q[0] and q[1]<=d)]
        seg+=[(p,r,m,dict(o)) for p,r in cut if r-p>=8 or m=='heli']
    off=[(T(a),T(b)) for key in('u','rail') for a,b in s.get(key,())]   # 地下と線路では、地上の道に寄せない
    seg=sorted(seg+over,key=lambda q:q[0]); K=[]; OB=[]; hint=[(T(a),T(b),z) for a,b,z in s.get('z',())]
    for n,(a,b,m,o) in enumerate(seg):
        nt=seg[n+1][0] if n+1<len(seg) else B; pb=max(seg[n-1][1],A) if n else A
        note=o.get('note')
        if m in('ride','gap'):
            K.append(dict(t=a,mode=m,note=note,conf=o.get('conf','中'),**({'with':o['with']} if m=='ride' else {'x':o['at'][0],'y':o['at'][1],'z':o['at'][2] if len(o['at'])>2 else None}))); continue
        ob=[(t,*fix(v),(SG[m][0]*(1 if v[0]>.6 else 1.35 if v[0]>.5 else 1.8))) for t,v in P.items() if a<=t<=b and KD[v[4]] in ((m,) if m in('car','heli') else ('car',) if m=='bike' else ('foot',)) and not o.get('fixonly')]
        ob+=[(T(q[0]),q[1],q[2],1.0) for q in o.get('fix',())]
        if m=='lying' and 'at' in o: ob=[(a,o['at'][0],o['at'][1],1.0)]
        if not ob: print('!! 点なし',k,a,b,m); continue
        # 区間の端は、抜けが短ければ次の区間の頭までつなぐ
        lo=a; hi=b
        if n+1<len(seg) and seg[n+1][2]=='lying' and 0<=nt-b<15:   # 倒れた場所へつなぐ
            w=seg[n+1][3]; w=w['at'] if 'at' in w else w['fix'][0][1:]; hi=max(b,nt-.4); ob.append((hi,w[0],w[1],1.0))
        ob.sort(); OB+=[(t,x,y,m) for t,x,y,_ in ob]; real=[q[0] for q in ob]
        run=lambda w,f=1: smooth(w,lo,hi,SG[m][1]*o.get('acc',1)*f,1.0 if m!='heli' else 2.0,0 if m=='heli' else 99 if m=='lying' or m=='foot' and o.get('fixonly') else 3) if len(w)>1 or hi>lo else [(a,w[0][1],w[0][2],3,0)]
        R=run(ob); w=along(ob,off,{T(q[0]) for q in o.get('fix',())}) if m in('car','bike') else ob
        keep=[]
        if w!=ob:   # ばらつき（確かさの元）は、道に沿って補う前の値を使う
            R0,z0=R,heights([(*r[:3],m) for r in R],hint+([(a,b,o['z'])] if 'z' in o else []),[(T(a),T(b)) for a,b in s.get('u',())]); t0=[r[0] for r in R0]; at=lambda t,c: float(np.interp(t,t0,c)); R=[]
            for t,x,y,_,d in run(w,2):   # 橋の上と下に道が重なる所だけは、道に寄せる前の位置と高さのまま（60mかけてなめらかに移る）
                x0,y0=at(t,[r[1] for r in R0]),at(t,[r[2] for r in R0]); f=min(1,math.hypot(max(TWO[0]-x0,0,x0-TWO[1]),max(TWO[2]-y0,0,y0-TWO[3]))/60); f=f*f*(3-2*f)
                R.append((t,x0+(x-x0)*f,y0+(y-y0)*f,at(t,[r[3] for r in R0]),d))
                if f<.5: keep.append((t-.01,t+.01,at(t,z0)))
        if m=='heli':
            alt=o.get('alt') or s.get('alt'); zz=[]
            for t,x,y,*_ in R:
                v=alt_at(k,t); g=ground(x,y); zz.append(v if v is not None else g+60)
        else:
            pts=[(t,x,y,m) for t,x,y,*_ in R]; zz=heights(pts,hint+[(a,b,z) for z in ([o['z']] if 'z' in o else [])]+keep,[(T(a),T(b)) for a,b in s.get('u',())])
        q=[]
        for (t,x,y,sd,_),z in zip(R,zz):
            dt=min(abs(t-u) for u in real)   # 確かさは、読めた点からの離れで決める（道に沿って補った点は数えない）
            if m!='heli' and any(T(a)<=t<=T(b) for a,b in s.get('u',())): x,y=snap(x,y,z)
            L1={'heli':16,'car':9,'bike':9}.get(m,4.5); q.append((t,x,y,z,0 if o.get('fixonly') or m=='lying' or (sd<L1 and dt<=6) else 1 if dt<=20 else 2))
        if m not in('heli',) and len(q)>4:
            zz=np.array([r[3] for r in q]); five=np.convolve(np.pad(zz,2,'edge'),np.ones(5)/5,'valid'); zz=np.where([bridge(r[1],r[2]) for r in q],five,even(zz)) if m in('car','bike') and not any(T(c)<=q[-1][0] and q[0][0]<=T(d) for c,d in s.get('u',())) else five; q=[(*r[:3],float(z),r[4]) for r,z in zip(q,zz)]
        if m in('foot','lying'):   # 床へ寄せたときの急な横ずれをならす
            xy=np.array([(r[1],r[2]) for r in q]); tt=np.array([r[0] for r in q])
            for _ in range(12):
                if len(q)<4: break
                v=np.hypot(*np.diff(xy,axis=0).T)/np.maximum(np.diff(tt),.1); bad=[i for i in np.nonzero((v>7.6)&(v<22))[0]]
                if not bad: break
                n2=xy.copy()
                for i in bad:
                    for j in range(max(1,i-3),min(len(q)-1,i+5)): n2[j]=(xy[j-1]+2*xy[j]+xy[j+1])/4
                xy=n2
            q=[(r[0],float(p[0]),float(p[1]),*r[3:]) for r,p in zip(q,xy)]
        MD=[m]*len(q)
        if m=='foot':   # 走れない速さが続く所は、乗り物での移動とみなす
            i=0
            while i<len(q)-1:
                j=i
                while j<len(q)-1 and math.hypot(q[j+1][0+1]-q[j][1],q[j+1][2]-q[j][2])/max(q[j+1][0]-q[j][0],.1)>8.5: j+=1
                if j>i and sum(math.hypot(q[e+1][1]-q[e][1],q[e+1][2]-q[e][2]) for e in range(i,j))>35: MD[i:j]=['car']*(j-i)
                i=max(j,i+1)
        mt={r[0]:w for r,w in zip(q,MD)}; parts=[]
        for r,w in zip(q,MD):
            if parts and parts[-1][0]==w: parts[-1][1].append(r)
            else:
                if parts: parts[-1][1].append(r) if w!=parts[-1][0] else 0
                parts.append((w,[r]))
        SQ=[];seen=set()
        for w,g in parts:
            for r in simplify(g,.7 if w in('foot','lying') else 2.0 if w=='heli' else 1.4):
                if r[0] not in seen: seen.add(r[0]); SQ.append(r)
        for r in SQ and sorted(SQ) or simplify(q,.7 if m in('foot','lying') else 2.0 if m=='heli' else 1.4): K.append(dict(t=r[0],x=r[1],y=r[2],z=r[3],mode=mt[r[0]],conf='高中低'[max(r[4],o.get('c',0),1 if mt[r[0]]!=m else 0)],note=note,**({'jump':True} if o.get('jump') and r[0]==q[0][0] else {}),**({'hard':True} if o.get('hard') and r[0]==q[0][0] else {})))
    for a,b,x in s.get('notes',()):   # 区間を分けずに、説明や動きだけを付け替える
        for q in K:
            if T(a)<=q['t']<=T(b) and not q.get('note'): q['note']=x
    for a,b,x in s.get('confs',()):
        for q in K:
            if T(a)<=q['t']<=T(b): q['conf']=x
    for a,b,x in s.get('modes',()):
        for q in K:
            if T(a)<=q['t']<=T(b): q['mode']=x
    K.sort(key=lambda q:q['t']); o=[]
    if K and K[0]['t']>A+25 and 'x' in K[0] and K[0]['mode']!='gap':   # 最初に測れた時刻より前は出さない
        K[0]['jump']=True; K.insert(0,dict(K[0],t=A,mode='gap',note='この間は画面から位置を読めていません',conf='低',jump=False))
    for q in K:
        if o and q['t']<=o[-1]['t']+.05: q['t']=round(o[-1]['t']+.1,2)
        # 測れない間に遠くへ動いていたら、つながず「不明」にする
        if o and 'x' in q and 'x' in o[-1] and o[-1]['mode']!='gap' and not q.get('jump'):
            d=math.hypot(q['x']-o[-1]['x'],q['y']-o[-1]['y']); dt=q['t']-o[-1]['t']
            if dt>45 and d>60 and not s.get('nogap'): o.append(dict(o[-1],t=o[-1]['t']+1,mode='gap',note='この間は画面から位置を読めていません',conf='低')); q['jump']=True
            elif d/max(dt,.1)>max({'heli':85,'car':80,'bike':70}.get(w['mode'],14) for w in (q,o[-1]))*(1.3 if q['mode']==o[-1]['mode'] in('car','bike') else 1):   # 降りる瞬間は、乗り物の速さで見る。走り続けている間の少しの速すぎは、読みの誤差
                q['jump']=True; print(f"  跳び {k} {int(q['t'])//60}:{int(q['t'])%60:02d} {o[-1]['mode']}→{q['mode']} {d:.0f}m/{dt:.0f}秒")
        o.append(q)
    o,log=FL.reroute(o,sorted((t,x,y) for t,x,y,_ in OB))   # 地下で壁を抜ける所を、通路に沿ってつなぎ直す
    for g in log: print('  要確認',k,f'{int(g[0])//60}:{int(g[0])%60:02d}',g[1],*map(round,g[2:]))
    return o
ALT={}
def alt_at(k,t):
    if k not in ALT:
        try: ALT[k]=sorted((float(a),float(b)) for a,b in json.load(open(HERE/f'measured/{k}.alt.json')).items())
        except FileNotFoundError: ALT[k]=[]
    L=ALT[k]
    if not L: return None
    x=[a for a,_ in L]; i=int(np.searchsorted(x,t)); i=min(max(i,1),len(L)-1); (a,u),(b,v)=L[i-1],L[i]; return u+(v-u)*min(max((t-a)/(b-a),0),1) if b-a<60 else None
if __name__=='__main__':
    import multiprocessing as mp
    names=A_.ids or list(S)
    with mp.get_context(win.HOW).Pool(3) as ex: R=dict(zip(names,ex.map(person,names,1)))
    old={}
    if A_.ids and CACHE.exists(): old=json.load(open(CACHE))
    old.update(R); json.dump(old,open(CACHE,'w'),ensure_ascii=False)
    M=['foot','car','bike','heli','lying','ride','gap']; NT=[]; out=[]
    def ni(n):
        if not n: return -1
        if n not in NT: NT.append(n)
        return NT.index(n)
    for k,L in old.items():
        rows=[]
        for q in L:
            r=[round(q['t'],1),M.index(q['mode']),'高中低'.index(q['conf']),ni(q.get('note')),(1 if q.get('jump') else 0)+(2 if q.get('hard') else 0)+(4 if q.get('tight') else 0)]
            r+= [q['with']] if q['mode']=='ride' else [round(q['x'],1),round(q['y'],1),None if q['z'] is None else round(q['z'],1)]
            rows.append(r)
        out.append(f' {k}:'+json.dumps(rows,ensure_ascii=False,separators=(',',':')))
    open(OUT,'w').write('// 測定した経路: [秒, 動き, 確かさ, 説明, 印, x, y, z] か [秒, …, 同乗の相手]\nexport const MODES='+json.dumps(M)+';\nexport const NOTES='+json.dumps(NT,ensure_ascii=False)+';\nexport const TRACKS={\n'+',\n'.join(out)+'\n};\n')
    # 位置を読めたコマの数。捨てた誤照合は数えない
    ms={}
    for k in old:
        p=HERE/f'measured/{k}.json'; s=S.get(k,{})
        if s.get('nofile') or s.get('src') or not os.path.exists(p): continue
        ms[k]=len({int(t/5+.5) for t,v in load(k).items() if len(v)>5 or not any(T(a)<=t<=T(b) for a,b in s.get('drop',()))})   # 5秒ごとに数える
    open(OUT,'a').write('export const MEASURED='+json.dumps(ms)+';\n')
    for k,L in R.items():
        c=Counter(q['mode'] for q in L); print(k,len(L),dict(c))
    print(os.path.getsize(OUT)//1024,'KB')
