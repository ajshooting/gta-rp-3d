"""capture_inline.js が返した画像を、ツール結果の保存フォルダから取り出す: uv run import_sheets.py <ツール結果のフォルダ> <出力フォルダ>
名前.シート.webp と 名前.シート.meta（幅,高さ,列,コマ数）ができる。取り出し済みのファイルは <出力>/.seen に覚える。
対象のファイル名は mcp-Claude_Browser-*.txt。ほかのツールなら3つ目の引数で指定する。4つ目の引数（コンマ区切り）があれば、名前がそのどれかで始まる画像だけを取り出す"""
import win  # Windows のときだけ、文字コードなどを整える
import sys,glob,json,base64,os,re
src,out=sys.argv[1:3]; pat=sys.argv[3] if len(sys.argv)>3 else 'mcp-Claude_Browser-*.txt'; only=tuple(filter(None,(sys.argv[4] if len(sys.argv)>4 else '').split(','))); mine=lambda n:not only or n.startswith(only); os.makedirs(out,exist_ok=True); seen=os.path.join(out,'.seen'); done=set(open(seen).read().split('\n')) if os.path.exists(seen) else set()
part={}
for f in sorted(glob.glob(os.path.join(src,pat)),key=os.path.getmtime):
    b=os.path.basename(f)
    if b in done: continue
    s=open(f).read(); left=False
    for m in re.finditer(r'@@([\w.-]+)\|([^|]*)\|data:image/(\w+);base64,([A-Za-z0-9+/=]+)',s):
        if not mine(m[1]): left=True; continue
        p=os.path.join(out,m[1]+'.'+m[3]); open(p,'wb').write(base64.b64decode(m[4])); open(os.path.join(out,m[1]+'.meta'),'w').write(m[2]); print(p,m[2][:60],os.path.getsize(p)//1024,'KB')
    for m in re.finditer(r'##([^|#]+)\|([^|]*)\|(\d+)/(\d+)\|([A-Za-z0-9+/=]*)##',s):
        if not mine(m[1]): left=True; continue
        q=part.setdefault((m[1],m[2],int(m[4])),{}); q[int(m[3])]=(m[5],b); left=True
    if not left: done.add(b)
wait={v[1] for (_,_,tot),q in part.items() if len(q)<tot for v in q.values()}  # まだ途中の画像が入っているファイルは、次も読む
for (n,meta,tot),q in part.items():
    if len(q)<tot: print('途中',n,len(q),'/',tot); continue
    p=os.path.join(out,n+'.webp'); open(p,'wb').write(base64.b64decode(''.join(q[i][0] for i in range(tot)))); open(os.path.join(out,n+'.meta'),'w').write(meta); print(p,meta,os.path.getsize(p)//1024,'KB'); done.update({v[1] for v in q.values()}-wait)
open(seen,'w').write('\n'.join(sorted(done)))
