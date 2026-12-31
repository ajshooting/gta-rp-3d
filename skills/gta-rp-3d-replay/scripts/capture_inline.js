// コマの切り出し（画像をツールの結果として返す版）。capture.js と同じことを、スクリーンショットなしで行う。配信ページで丸ごと実行する。
// 1) G.cap('alice', { j0, times: G.T(600, 3600, 5), sheets: { m: { crop: [左, 上, 幅, 高さ]（割合）, w: 100, cols: 20 }, big: { crop: [0, 0, 1, 1], w: 480, cols: 4, lab: 1 } } })
//    途中で場所が変わる動画は crop を [[この時刻から, [左, 上, 幅, 高さ]], …] と書く
//    WebP は高さ16383pxまで。超えると空の画像になるので、超えそうなら列（cols）を自動で増やす
//    lab: 1 は各コマに動画の時刻を書く。minh: 700 より低い画質しか無い動画では minh を下げる
// 2) await G.fin('alice')   終わるまで待つ（1回38秒まで。終わっていなければもう一度）。err・blank が出ていないか見る
// 3) G.out('alice')         @@名前.シート|幅,高さ,列,コマ数|画像@@ を返す。長いのでツールの結果はファイルに保存される → import_sheets.py で取り出す
window.G=(()=>{const wait=ms=>new Promise(r=>setTimeout(r,ms)),J={};
const ad=()=>!!document.querySelector('#movie_player.ad-showing');
// need = 切り出す最初の時刻。それより短い動画は広告なので使わない（広告は飛ばさず、終わるのを待つ）
const vid=(need=20)=>[...document.querySelectorAll('video')].filter(q=>q.duration>need).sort((p,q)=>q.videoWidth-p.videoWidth)[0];
// 飛び先が動画の区切り（10秒ごとなど）とぴったり同じだと、読み込んだ範囲がその直後から始まり、いつまでも終わらない（Twitch）。そのときは範囲の頭へ少しずらす
const nudge=(v,t)=>{for(let i=0;v.seeking&&i<v.buffered.length;i++){const b=v.buffered.start(i);if(b>t&&b<t+1){v.currentTime=b+.05;return}}};
const seek=(v,t)=>new Promise(r=>{let d=0;const n=setInterval(()=>nudge(v,t),700),f=()=>{if(d)return;d=1;clearInterval(n);v.removeEventListener('seeked',f);r()};v.addEventListener('seeked',f);v.currentTime=t;setTimeout(f,9000)});
const T=(a,b,s)=>{const o=[];for(let t=a;t<=b+1e-6;t+=s)o.push(t);return o};
const hms=t=>Math.floor(t/3600)+':'+String(Math.floor(t%3600/60)).padStart(2,'0')+':'+String(Math.floor(t%60)).padStart(2,'0');
const tiny=Object.assign(document.createElement('canvas'),{width:16,height:9}).getContext('2d',{willReadFrequently:true});
const mini=v=>{tiny.drawImage(v,0,0,16,9);return tiny.getImageData(0,0,16,9).data},dark=v=>mini(v).every((q,i)=>i%4===3||q<6);
async function run(name,o){const st=J[name]={name,done:0,n:o.times.length,blank:[],fin:false,same:0,S:{}},need=Math.max(20,o.j0+o.times.find(t=>t!=null));
 let v,ok=0;for(let i=0;i<600;i++){const m=document.querySelector('#movie_player');try{m?.mute();if(!v&&i%6===5)m?.playVideo?.();m?.setPlaybackQualityRange('hd1080','hd1080')}catch{}v=vid(need);if(v&&!ad()&&v.videoHeight>=(o.minh||700)){v.muted=true;if(v.readyState>=2){ok=v.videoHeight===ok[0]?[ok[0],ok[1]+1]:[v.videoHeight,0];if(ok[1]>5){v.pause();break}}v.play().catch(()=>{})}await wait(500)} // 画質が落ち着くまで3秒待つ。切りかえの途中で止めると、Twitch は飛べる範囲が縮んだままになる。長い広告があるので5分まで待つ。自動で再生されないページは playVideo で始める
 if(!v||ad()){st.err='no video';st.fin=true;return}
 let vw=v.videoWidth,vh=v.videoHeight;st.vid=vw+'x'+vh;
 for(const k in o.sheets){const q={...o.sheets[k]},f=q.crop[0][1]||q.crop,h=Math.round(q.w*f[3]*vh/(f[2]*vw)),c=document.createElement('canvas');while(h*Math.ceil(o.times.length/q.cols)>16000)q.cols++;c.width=q.w*q.cols;c.height=h*Math.ceil(o.times.length/q.cols);const g=c.getContext('2d');g.imageSmoothingQuality='high';st.S[k]={c,g,w:q.w,h,cols:q.cols,crop:q.crop,lab:q.lab,q:q.q}}
 let i=0;for(const t of o.times){if(st.stop)break;if(t==null){i++;st.done=i;continue}
  for(let z=0;z<600&&(ad()||!(v.duration>need));z++){v=vid(need)||v;v.muted=true;v.play().catch(()=>{});await wait(500)} // 途中で広告が入ったら、終わるのを待つ（動画の部品が入れ替わることがあるので、毎回探し直す）
  if(ad()||!(v.duration>need)){st.err='途中の広告が終わらない';break}
  st.len=Math.max(st.len||0,v.duration);for(let z=0;z<60&&o.j0+t>v.duration-1&&o.j0+t<st.len-1;z++){v.play().catch(()=>{});await wait(250);v.pause()}
  if(o.j0+t>v.duration-1&&o.j0+t<st.len-1){st.err='動画の長さが途中で縮んだ。ページを読み込み直して、もう一度';break}
  if(o.j0+t>v.duration-1||o.j0+t<0){st.over=(st.over||0)+1;i++;st.done=i;continue}  // 録画が始まる前・終わった後。黒いコマのまま進む
  await seek(v,o.j0+t);for(let q=0;q<100&&(v.seeking||v.readyState<2);q++)await wait(100);await wait(50);
  if(v.readyState<2){st.blank.push(t);i++;if(st.blank.length>4&&o.times[i-5]===st.blank.at(-5)){st.err='stalled';break}continue}
  for(let z=0;z<3&&dark(v);z++){await v.play().catch(()=>{});await wait(350);v.pause();await seek(v,o.j0+t+.01*(z+1));await wait(150)}
  for(let z=0;z<40&&v.videoHeight<(o.minh||700);z++){v.play().catch(()=>{});await wait(250);v.pause();if(z%8===7)await seek(v,o.j0+t)} // 画質が切りかわる途中のコマを撮らない
  vw=v.videoWidth;vh=v.videoHeight;
  {const q=mini(v).join();st.run=q===st.last?(st.run||0)+1:0;st.last=q;st.same=Math.max(st.same,st.run)}
  for(const k in st.S){const s=st.S[k],[x,y,w,h]=Array.isArray(s.crop[0])?s.crop.filter((c,j)=>!j||c[0]<=t).at(-1)[1]:s.crop,X=(i%s.cols)*s.w,Y=Math.floor(i/s.cols)*s.h;s.g.drawImage(v,x*vw,y*vh,w*vw,h*vh,X,Y,s.w,s.h);if(s.lab){s.g.font='bold 15px monospace';s.g.fillStyle='#000';s.g.fillRect(X,Y,76,18);s.g.fillStyle='#fff';s.g.fillText(hms(t),X+3,Y+14)}}
  i++;st.done=i;st.t=t}
 if(!st.err&&st.over>=st.n)st.err='この録画に、この時間は入っていない';
 if(!st.err&&st.same>7)st.err='同じ絵が'+(st.same+1)+'コマ続く（広告か待機画面かもしれない。画面を見て、やり直す）';
 st.fin=true}
const cap=(name,o)=>{for(const k in J)if(!J[k].fin)J[k].stop=true;run(name,o);return'started'};
const stat=()=>Object.values(J).map(s=>[s.name,s.done+'/'+s.n,s.vid,s.err,s.blank.length,s.fin].join(' ')).join('\n');
async function fin(name,sec=38){for(let i=0;i<sec*4&&!(J[name]&&J[name].fin);i++)await wait(250);return stat()}
const out=(name,q=.9,ks)=>(ks||Object.keys(J[name].S)).map(k=>{const s=J[name].S[k];return'@@'+name+'.'+k+'|'+[s.w,s.h,s.cols,J[name].n].join(',')+'|'+s.c.toDataURL('image/webp',q)+'@@'}).join('\n')+' '.repeat(60000);
// 開いている動画の仕事（auto.py が作る window.GJ）を順に行う（YouTube・Twitch 以外のサイトでは G.auto('動画のID')）。終わったら、人なら G.save() でファイルに保存、AI なら G.parts() で取り出す
const key=()=>new URLSearchParams(location.search).get('v')||(location.pathname.match(/videos\/(\d+)/)||[])[1];
async function auto(id){const q=(window.GJ||{})[id||key()];G.names=null;if(!q)return G.msg='この動画の仕事はありません';for(const c of q){G.msg=c.name+' を切り出し中';await run(c.name,c)}G.names=q.map(c=>c.name);for(const n of G.names)if(!J[n].err&&J[n].blank.length>J[n].n/5)J[n].err=J[n].blank.length+'コマが空き';const e=G.names.filter(n=>J[n].err);return G.msg=e.length?'失敗: '+e.map(n=>n+' '+J[n].err).join(' / '):'終わり。G.save() で保存'}
const save=()=>{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([G.names.map(n=>out(n)).join('\n').replace(/ +$/gm,'')],{type:'text/plain'}));a.download='gta-'+G.names[0].split('-')[0]+'-'+Date.now()+'.txt';a.click();return a.download};
// 1回の戻り値を約4MBに分ける（ブラウザの道具が返せるのは、1回に約4.2MBまで。超えた分は黙って落ちる）。await G.parts() → 全部で何個か（「まだ」ならもう一度）、await G.parts(0), await G.parts(1), … → 中身（import_sheets.py がつなぐ）
// 画像にするのは裏で行う（toDataURL だと、大きなシートでページが固まり、時間切れになる）。画質はシートの q（書かなければ .9）
const pack=async names=>{const L=[];for(const n of names)for(const [k,s] of Object.entries(J[n].S)){const b=await new Promise(r=>s.c.toBlob(r,'image/webp',s.q||.9)),d=await new Promise(r=>{const f=new FileReader();f.onload=()=>r(f.result.split(',')[1]);f.readAsDataURL(b)});L.push([n+'.'+k+'|'+[s.w,s.h,s.cols,J[n].n].join(','),d])}return L};
const bins=(L,max=4.05e6)=>{const o=[[]];let room=max;for(const [h,d] of L){const P=[];for(let z=0;z<d.length;){if(room<3e4){o.push([]);room=max}const n=Math.min(room-200,d.length-z);P.push([o.length-1,d.slice(z,z+n)]);z+=n;room-=n+200}P.forEach(([b,x],i)=>o[b].push('##'+h+'|'+i+'/'+P.length+'|'+x+'##'))}return o.map(q=>q.join('\n')+'\n'+' '.repeat(60000))};
let P=null;const parts=async i=>{if(!G.names)return 'まだ終わっていません：'+(G.msg||'G.auto() を先に');if(!P||P.k!==G.names.join()){const p=P={k:G.names.join(),L:null};pack(G.names).then(L=>p.L=bins(L))}
 for(let z=0;z<100&&!P.L;z++)await wait(250);return !P.L?'まだ':i==null?P.L.length:P.L[i]};
// 何人ぶんかを、1つのタブで続けて切り出す。G.many() で GJ の仕事を全部（YouTube なら YouTube、Twitch なら Twitch の動画だけ）、G.many(['動画のID', …]) で選んだ物だけ。1人終わるごとに画像に縮めてためるので、メモリが増えない
// 待たずに返る。進み具合は G.now・G.log・G.stat()。同じタブで2回呼ばない（2つの仕事が1つの動画を取り合い、コマが混ざる）
// 取り出し：G.wrap() → まだ取り出していない人のぶんを約4MBずつにまとめ、「個数 と 入っている人」を返す（途中でもよい）。続けて G.pull(0), G.pull(1), … を1手に1つずつ。G.wrap(true) は、始めから全部をまとめ直す
const many=L=>{if(G.now&&G.now!=='全部終わり')return'まだ動いている：'+G.now;G.now='始める';const yt=document.querySelector('#movie_player'),hush=()=>{yt?.mute?.();document.querySelectorAll('video').forEach(v=>v.muted=true)};G.log=[];G.box??=[];(async()=>{for(const id of L||Object.keys(window.GJ||{}).filter(id=>/^\d{9,}$/.test(id)!==!!yt)){G.now=id;const q=GJ[id],d0=vid(3)?.duration;
 if((yt?yt.getVideoData().video_id:key())!==id){if(yt)yt.loadVideoById(id,Math.max(0,q[0].j0+q[0].times.find(t=>t!=null)));else{history.pushState({},'','/videos/'+id);dispatchEvent(new PopStateEvent('popstate',{state:{}}))}
  let k=0;for(;k<600;k++){await wait(500);hush();const v=vid(3);if(v&&v.duration!==d0&&!ad())break}if(k>=600){G.log.push(id+' 切りかわらない');continue}await wait(2000)}
 hush();const m=await auto(id);G.log.push(id+' '+m);const ok=(G.names||[]).filter(n=>!J[n].err);G.box.push(...await pack(ok));for(const n of G.names||[])for(const s of Object.values(J[n].S))s.c.width=s.c.height=1}G.names=null;G.now='全部終わり'})();return'started'};
let sent=0;const wrap=all=>{const L=G.box.slice(all?0:sent);sent=G.box.length;G.bins=bins(L);return G.bins.length+'個 '+[...new Set(L.map(q=>q[0].split('.')[0]))].join(' ')+' / '+G.now};
const pull=i=>G.bins?.[i]??'先に G.wrap()';
return{cap,fin,stat,out,T,J,vid,hms,auto,save,parts,many,wrap,pull}})();'ok'
