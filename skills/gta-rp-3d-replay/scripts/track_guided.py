# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9"]
# ///
"""FollowBoard の粗い位置を手がかりに、近くだけを探す速い照合。良く合ったコマから前後へ伸ばして、足りない所を埋める。

例: uv run track_guided.py --atlas atlas.webp --sheet cap/alice.m.webp --replay replay.json --slug alice --fb-shift -21600 \
      --t0 600 --step 5 --cams FHC --out out/alice.json
シートの横に .meta（幅,高さ,列,コマ数。import_sheets.py が作る）があれば、--cell --cols --n は要らない。
replay.json は B/events/<イベント>/live-map/replay/<日付> の中身。--fb-shift は、その秒を「基準の日の0時からの秒」に直す値。
FollowBoard に記録がない人・大きくずれている人は、track_minimap.py で地図全体から探す。出力の形は同じ。
記録が途切れる場所（VCR STORY 2026 の空港の中など）は、--hole でその範囲を渡す。前後45秒に記録がないコマは、その中を探す。"""
import os,sys,json,math,time,argparse,bisect
for k in ("OPENBLAS_NUM_THREADS","VECLIB_MAXIMUM_THREADS","OMP_NUM_THREADS"): os.environ.setdefault(k,"1")
import numpy as np,multiprocessing as mp
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import minimap
from win import HOW
from minimap import World,cells,hide,coarse,viterbi,VMAX
G={}
def load(g,style): G.update(g); minimap.STYLE=style  # 子が最初に1回呼ぶ。fork なら同じ物をさし直すだけ、spawn（Windows）なら地図と画像を受け取る
def pk(cd,k,gap=45,low=.3):
    o=[]
    for q in cd:
        if q[0]<low: break
        if all(math.hypot(q[1]-p[1],q[2]-p[2])>gap for p in o): o.append(q)
    return o[:k]
import cv2
from minimap import CAM,cell_feat,style,usable,cma,MP
class Fit:
    def __init__(s,W,F,m,base,lv,n,st):
        A,B,k,cx,cy=base; h,w=F.shape[:2]; Y,X=np.nonzero(m); v=(cy*h-Y-.5)/w; ok=1-k*v>.3; Y,X,v=Y[ok],X[ok],v[ok]
        if len(Y)>n: q=np.random.default_rng(1).choice(len(Y),n,False); Y,X,v=Y[q],X[q],v[q]
        d=1-k*v; s.U=(A*(X+.5-cx*w)/w/d).astype(np.float32); s.V=(B*v/d).astype(np.float32); f=F[Y,X]; s.f=f-f.mean(0); s.n=math.sqrt((s.f**2).sum())+1e-6; s.W,s.L,s.mp=W,W.lv[st,lv],MP*lv
    def __call__(s,p):
        a=math.radians(p[2]); c,q=math.cos(a),math.sin(a)
        mx=(p[0]+s.U*c+s.V*q-s.W.x0)/s.mp-.5; my=(s.W.y1-p[1]+s.U*q-s.V*c)/s.mp-.5
        R=cv2.remap(s.L,mx.astype(np.float32)[None],my.astype(np.float32)[None],cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)[0]; R=R-R.mean(0)
        return float((R*s.f).sum()/s.n/(math.sqrt((R*R).sum())+1e-6))
def refine(W,c,cam,cand,it=11):
    base=CAM[cam]; m=usable(c,base[4]); st=style(cam); hf=cell_feat(c,cam,half=True); hm=cv2.resize(m.astype(np.uint8),None,fx=.5,fy=.5,interpolation=cv2.INTER_AREA)>0
    f=Fit(W,hf,hm,base,4,700,st); b=max((cma(f,[r[1],r[2],r[3]],[16,16,5],it,9,0) for r in cand),key=lambda b:b[0]); g=Fit(W,cell_feat(c,cam),m,base,2,2600,st); return cma(g,b[1],[4,4,1],5,8,0)
def look(a):
    i,cam,x,y,R,fine=a; c=G['CS'][i]
    if c is None: return i,[]
    st=18 if R<130 else 26 if R<320 else 40
    if fine==2:      # 粗い記録がない所：--hole の範囲を全部
        x0,x1,y0,y1=G['hole']; o=[]
        for q in sorted(((*q,cm) for cm in cam for q in pk(coarse(G['W'],c,cm,x0,x1,y0,y1,48,15,14,200),3,130)),reverse=True)[:5]:
            s,p=refine(G['W'],c,q[4],[q]); o.append([round(float(s),3)]+[round(float(v),1) for v in p]+[q[4]])
        return i,o
    o=[]; cd=[]
    for cm in cam: cd+=[(*q,cm) for q in pk(coarse(G['W'],c,cm,x-R,x+R,y-R,y+R,st,12,10,200),2)]
    cd.sort(reverse=True)
    for q in cd[:2 if fine else 3]:
        s,p=refine(G['W'],c,q[4],[q]); o.append([round(float(s),3)]+[round(float(v),1) for v in p]+[q[4]])
    return i,o
def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ('atlas','sheet','replay','slug','out'): ap.add_argument('--'+k,required=True)
    ap.add_argument('--cell',help='幅x高さ'); ap.add_argument('--cols',type=int); ap.add_argument('--n',type=int)
    ap.add_argument('--t0',type=float,required=True); ap.add_argument('--step',type=float,default=5); ap.add_argument('--fb-shift',type=float,default=0)
    ap.add_argument('--area',type=float,nargs=4,default=(-2700,1700,-3000,1000),metavar=('x0','x1','y0','y1')); ap.add_argument('--patch',default='none')
    ap.add_argument('--hide',type=float,nargs='+',help='隠れている所 x0 y0 x1 y1（枠に対する割合）'); ap.add_argument('--cams',default='FHC'); ap.add_argument('--workers',type=int,default=4)
    ap.add_argument('--hole',type=float,nargs=4,metavar=('x0','x1','y0','y1'),help='粗い記録が途切れる場所の範囲')
    ap.add_argument('--style',default='auto',choices=('auto','city','color'),help='auto=徒歩は濃淡・乗り物は色で合わせる（ふつうはこれ）'); a=ap.parse_args(); minimap.STYLE=a.style
    if a.cell: w,h=map(int,a.cell.split('x')); cols,n=a.cols,a.n
    else: w,h,cols,n=map(int,open(os.path.splitext(a.sheet)[0]+'.meta').read().split(','))
    t0_,st_=a.t0,a.step; G['W']=World(a.atlas,tuple(a.area),a.patch); G['CS']=cells([a.sheet],cols,w,h,99,n); hide(G['CS'],a.hide)
    r=json.load(open(a.replay)); P=[p for t in r['tracks'] if t['streamerSlug']==a.slug for p in t['points']]; P=sorted((p[0]+a.fb_shift,p[1],p[2]) for p in P); P=[p for p in P if t0_-120<=p[0]<=t0_+st_*n+120]; T=[p[0] for p in P]
    if not P: raise SystemExit(a.slug+': FollowBoard の記録がありません。track_minimap.py を使ってください')
    def fb(t):
        if not P: return None
        k=bisect.bisect(T,t); o=[]
        for q in (k-1,k):
            if 0<=q<len(P): o.append(P[q])
        o.sort(key=lambda p:abs(p[0]-t)); 
        if len(o)==2 and o[0][0]!=o[1][0] and abs(o[1][0]-o[0][0])<90:
            u=(t-o[0][0])/(o[1][0]-o[0][0]); return o[0][1]+(o[1][1]-o[0][1])*u,o[0][2]+(o[1][2]-o[0][2])*u,min(700,110+14*abs(o[0][0]-t)+.25*math.hypot(o[1][1]-o[0][1],o[1][2]-o[0][2]))
        return o[0][1],o[0][2],min(900,130+22*abs(o[0][0]-t))
    t0=time.time(); C={}; G['hole']=a.hole
    def add(res):
        for i,o in res:
            L=C.setdefault(i,[])
            for q in o:
                if q[0]>=.42 and all(q[4]!=s[4] or math.hypot(q[1]-s[1],q[2]-s[2])>10 for s in L): L.append(q)
            if not L: C.pop(i)
    J=[]
    for i in range(n):
        f=fb(t0_+st_*i)
        if a.hole and min((abs(u-t0_-st_*i) for u in T),default=999)>45:
            if i%3==0 and G['CS'][i] is not None: J.append((i,a.cams,0,0,0,2))
            continue
        if f and G['CS'][i] is not None: J.append((i,a.cams,*f,0))
    with mp.get_context(HOW).Pool(a.workers,load,(G,a.style)) as ex:
        add(ex.imap_unordered(look,J,4)); V=viterbi(C,st_)
        for rnd in range(5):      # 良いコマから前後へ
            J=[]
            for i in range(n):
                if G['CS'][i] is None or (i in V and V[i][0]>=.62): continue
                for d in (-1,1,-2,2):
                    q=V.get(i+d)
                    if q and q[0]>=.58:
                        J.append((i,q[4] if rnd<2 else a.cams,q[1],q[2],{'F':60,'H':340,'C':270}[q[4]]*(1 if abs(d)==1 else 1.5),1))
                        break
            J=[j for j in J if (j[0],j[1],round(j[2]),round(j[3])) not in G.setdefault('done',set())]
            if not J: break
            for j in J: G['done'].add((j[0],j[1],round(j[2]),round(j[3])))
            add(ex.imap_unordered(look,J,4)); V=viterbi(C,st_)
    P2={i:v for i,v in V.items()}
    json.dump({'t0':t0_,'step':st_,'P':P2},open(a.out,'w'))
    sc=[v[0] for v in P2.values()]; print(f"{a.slug}: {len(P2)}/{n} 中央値{np.median(sc):.2f} 0.6以上{sum(s>=.6 for s in sc)} {time.time()-t0:.0f}秒")
    from collections import Counter; print('  表示',Counter(v[4] for v in P2.values()))
    I=list(P2); hm=lambda t:f'{t//3600}:{t%3600//60:02d}:{t%60:02d}'; f=lambda i:hm(int(t0_+st_*i))
    g=[(f(p),f(q),(q-p)*st_) for p,q in zip(I,I[1:]) if q-p>4]; print('  抜け',g[:14])
    J=[]
    for p,q in zip(I,I[1:]):
        d=math.hypot(P2[p][1]-P2[q][1],P2[p][2]-P2[q][2])/(st_*(q-p))
        if d>1.6*max(VMAX[P2[p][4]],VMAX[P2[q][4]]): J.append((f(p),f(q),round(d)))
    print('  跳び',J[:12])
if __name__=='__main__': main()
