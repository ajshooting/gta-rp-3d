# 測定(measured/)＋人ごとの指定(spec.py) → ../tracks.js
#   uv run --no-project --with numpy,scipy python servers/vcr-story/2026-12-19_0010_union_shenrir/build/build.py [人のid …]
import sys,json,math,os,numpy as np
from mk import *
from spec import S
from collections import Counter
SK=HERE.parents[3]/'skills/gta-rp-3d-replay'; OUT=HERE.parent/'tracks.js'; CACHE=HERE/'tracks.json'
sys.path.insert(0,str(SK/'scripts'))
from floor import Floor
from roads import Roads
FL=Floor(str(SK/'assets/maps/union-underground/floor.npz'))
RD=Roads(HERE.parents[3]/'maps/los-santos/mapmask.js',3.1,-3.0)   # ずれは ../map.js の fit と同じ
KD={'F':'foot','C':'car','H':'heli'}
def T(s): return s if isinstance(s,(int,float)) else sum(float(v)*60**i for i,v in enumerate(reversed(s.split(':'))))
def fix(v):   # 徒歩・車の表示の、カメラ前後方向の癖（地下の床で検算した値）
    f={'F':-3.5,'C':4.5,'H':0}[v[4]]; h=math.radians(v[3]); return v[1]+f*math.sin(h),v[2]+f*math.cos(h)
TWO=(-170,50,-620,-460)   # 高速穴のまわり x0,x1,y0,y1。橋の上と下に道が重なっていて、平面の地図では選べない
def along(ob,off):   # 地上の車：測れた2点の間を、道に沿ってつなぐ。80m未満は直線と差が出ない。大きな遠回りになる所と、道から離れた所は直線のまま
    o=list(ob); two=lambda p:TWO[0]<p[1]<TWO[1] and TWO[2]<p[2]<TWO[3]
    for p,q in zip(ob,ob[1:]):
        if (q[0]-p[0]>7 or math.hypot(q[1]-p[1],q[2]-p[2])>=80) and not any(a<q[0] and p[0]<b for a,b in off) and not two(p) and not two(q) and RD.near(*p[1:3]) and RD.near(*q[1:3]): o+=[(*r[:3],9) for r in RD.fill(p,q,1.6)]
    return sorted(o)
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
def person(k,A=600,B=3600):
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
        R=run(ob); w=along(ob,off) if m in('car','bike') else ob
        keep=[]
        if len(w)>len(ob):   # ばらつき（確かさの元）は、道に沿って補う前の値を使う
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
            elif d/max(dt,.1)>max({'heli':85,'car':80,'bike':70}.get(w['mode'],14) for w in (q,o[-1])):   # 降りる瞬間は、乗り物の速さで見る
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
    names=[a for a in sys.argv[1:]] or list(S)
    with mp.get_context('fork').Pool(6) as ex: R=dict(zip(names,ex.map(person,names,1)))
    old={}
    if len(sys.argv)>1 and CACHE.exists(): old=json.load(open(CACHE))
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
    # 位置を読めたコマの数（601コマ中）。捨てた誤照合は数えない
    ms={}
    for k in old:
        p=HERE/f'measured/{k}.json'; s=S.get(k,{})
        if s.get('nofile') or s.get('src') or not os.path.exists(p): continue
        ms[k]=len({int(t/5+.5) for t,v in load(k).items() if len(v)>5 or not any(T(a)<=t<=T(b) for a,b in s.get('drop',()))})   # 5秒ごとに数える
    open(OUT,'a').write('export const MEASURED='+json.dumps(ms)+';\n')
    for k,L in R.items():
        c=Counter(q['mode'] for q in L); print(k,len(L),dict(c))
    print(os.path.getsize(OUT)//1024,'KB')
