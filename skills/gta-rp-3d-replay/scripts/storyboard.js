// 切り抜きを再生しないで、中身を一覧で見る（YouTube だけ）。再生バーに出る縮小画像を、時刻つきで並べる。何十本もの切り抜きから、場面が入っている物を探すときに使う。
// YouTube のどのページでもよいので、丸ごと実行してから：
//   await SB('動画のID', {from: 0, to: 600, cols: 10, w: 190})      from・to は動画の秒（書かなければ全部。1度に 240 枚まで。多いときは間引く）
//   await SB('動画のID', {crop: [0.6, 0, 1, 0.25], w: 300})          画面の一部だけを大きく（時計・無線の一覧・右上の札）。割合で x0 y0 x1 y1
//   SB.off()                                                         一覧を閉じる
// 返り値は { 題名, 長さ, 公開日, 何秒おき, 何枚 }。一覧はページの上に重ねて出るので、画面を撮って見る（画像は約320×180なので、小さい字は読めないことがある）
// 縮小画像が無い動画（会員限定・公開したばかり）は「縮小画像が無い」と返る。再生はしないので、広告も音も出ない
window.SB=(()=>{const off=()=>document.getElementById('sbgrid')?.remove();
const f=async(id,o={})=>{off();const h=await(await fetch('/watch?v='+id)).text(),pick=r=>(h.match(r)||[])[1]||'',spec=pick(/"playerStoryboardSpecRenderer":\{"spec":"(.*?)"/).replace(/\\u0026/g,'&').replace(/\\\//g,'/');
 const info={題名:pick(/<title>(.*?)<\/title>/).replace(/ - YouTube$/,''),長さ:+pick(/"lengthSeconds":"(\d+)"/),公開日:pick(/"publishDate":"([^"]+)"/).slice(0,10)};if(!spec)return{...info,err:'縮小画像が無い'};
 const [base,...lv]=spec.split('|'),L=lv.length-1,[W,H,n,c,r,ms,name,sigh]=lv[L].split('#'),step=+ms/1000||info.長さ/n,[x0,y0,x1,y1]=o.crop||[0,0,1,1],w=o.w||190,k=w/((x1-x0)*W),hh=(y1-y0)*H*k;
 let I=[...Array(+n).keys()].filter(i=>i*step>=(o.from||0)-step/2&&i*step<=(o.to??1e9));const by=Math.max(o.every?Math.round(o.every/step):1,Math.ceil(I.length/240),1);I=I.filter((_,j)=>j%by===0);
 const g=document.createElement('div');g.id='sbgrid';g.style.cssText='position:fixed;inset:0;z-index:2147483647;background:#000;overflow:auto;display:grid;align-content:start;gap:2px;grid-template-columns:repeat('+(o.cols||10)+','+w+'px)';
 await Promise.all(I.map(async i=>{const d=document.createElement('div'),m=document.createElement('img'),t=document.createElement('span'),p=Math.floor(i/(c*r)),q=i%(c*r),s=Math.round(i*step);d.style.cssText='position:relative;overflow:hidden;width:'+w+'px;height:'+hh+'px';
  m.src=base.replace('$L',L).replace('$N',name).replace('$M',p)+'&sigh='+sigh;m.style.cssText='position:absolute;max-width:none;transform-origin:0 0;transform:scale('+k+');left:'+-((q%c)+x0)*W*k+'px;top:'+-(Math.floor(q/c)+y0)*H*k+'px';
  t.textContent=Math.floor(s/60)+':'+String(s%60).padStart(2,'0');t.style.cssText='position:absolute;left:0;top:0;background:#000;color:#fff;font:11px monospace;padding:0 3px';d.append(m,t);g.append(d);await m.decode().catch(()=>{})}));
 document.body.append(g);return{...info,何秒おき:+(step*by).toFixed(1),何枚:I.length}};
f.off=off;return f})();'ok'
