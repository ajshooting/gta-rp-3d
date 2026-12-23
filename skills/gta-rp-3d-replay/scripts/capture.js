// 配信ページ（YouTube / Twitch のアーカイブ）のコンソールで動かす、コマの切り出し。
// 使い方（ブラウザ操作ツールの JavaScript 実行で、この中身をそのまま貼ってから）:
//   await gta.ready()                                  → 動画の準備を待つ（広告中は終わるまで待つ）
//   gta.start({ j0, times: gta.times(1020, 1500, 5), sheets: { m: { crop:[x,y,w,h], w:100, cols:12 } } })
//   gta.status()                                       → 進み具合。277コマで約4分
//   gta.show('m', 0, 12, 1280)                         → シートの0行目から12行を画面の左上に実寸で出す → そこをスクリーンショット
//   await gta.grid(j0, [1115,1116], 600, 2, crop)      → 少ない枚数をすぐ見る（38秒で打ち切る）
// err が 'no video' / 'stalled' のとき：広告中か、ブラウザの画面が隠れていて動画の読み込みが止まっている。表に出してからやり直す。blank は絵が取れなかった時刻。
// j0 = その動画で、基準の日の 00:00:00 が何秒目か。times は基準の日の 0時からの秒数。crop は画面に対する割合。
// shotW（1280 など）= ブラウザ操作ツールのスクリーンショットの横幅。これで画面の1画素＝シートの1画素になる。
window.gta = (() => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms)); let S = null; const sheets = {};
  const times = (a, b, s) => { const o = []; for (let t = a; t <= b; t += s) o.push(t); return o; };
  async function ready(sec = 38) {
    for (let i = 0; i < sec * 2; i++) {
      const mp = document.querySelector('#movie_player'), ad = mp && mp.classList.contains('ad-showing');
      if (mp) { try { mp.mute(); mp.setPlaybackQualityRange('hd1080', 'hd1080'); } catch { /* 画質の指定ができない版 */ } }
      const v = [...document.querySelectorAll('video')].filter((q) => q.duration > 20 && q.videoHeight >= 700).sort((p, q) => q.videoWidth - p.videoWidth)[0];
      if (v && !ad) { v.muted = true; if (v.readyState >= 2) { v.pause(); return v; } if (v.paused) v.play().catch(() => {}); } // 絵が届くまで再生しておく（止めたままだと読み込みが始まらないことがある）
      await wait(500);
    }
    return null;
  }
  const seek = (v, t) => new Promise((r) => { let d = false; const f = () => { if (d) return; d = true; v.removeEventListener('seeked', f); r(); }; v.addEventListener('seeked', f); v.currentTime = t; setTimeout(f, 9000); });
  async function run(o) {
    S = { done: 0, n: o.times.length, err: null, t: null, blank: [], fin: false, stop: false }; const st = S, v = await ready(o.wait || 90);
    if (!v) { st.err = 'no video'; return st; }
    st.vid = `${v.videoWidth}x${v.videoHeight}`; const vw = v.videoWidth, vh = v.videoHeight;
    for (const k in o.sheets) {
      const q = o.sheets[k], h = Math.round(q.w * q.crop[3] * vh / (q.crop[2] * vw)), c = document.createElement('canvas');
      c.width = q.w * q.cols; c.height = h * Math.ceil(o.times.length / q.cols); const g = c.getContext('2d'); g.imageSmoothingQuality = 'high';
      sheets[k] = { c, g, w: q.w, h, cols: q.cols, crop: q.crop };
    }
    let i = 0; const t0 = performance.now();
    for (const t of o.times) {
      if (st.stop || (o.limit && performance.now() - t0 > o.limit)) break;
      await seek(v, o.j0 + t); for (let q = 0; q < 100 && (v.seeking || v.readyState < 2); q++) await wait(120); await wait(60);
      if (v.readyState < 2) { // 絵が来ない：そのコマは空けておく（照合では飛ばされる）。続くなら止める
        st.blank.push(t); i++; st.done = i; if (st.blank.slice(-3).length === 3 && st.blank.at(-1) === t && o.times[i - 3] === st.blank.at(-3)) { st.err = 'stalled'; break; } continue;
      }
      for (const k in o.sheets) { const s = sheets[k], [x, y, w, h] = s.crop; s.g.drawImage(v, x * vw, y * vh, w * vw, h * vh, (i % s.cols) * s.w, Math.floor(i / s.cols) * s.h, s.w, s.h); }
      i++; st.done = i; st.t = t;
    }
    st.fin = true; return st;
  }
  function show(k, row0, rows, shotW) {
    const s = sheets[k]; let c = document.getElementById('__grid'); if (!c) { c = document.createElement('canvas'); c.id = '__grid'; document.documentElement.appendChild(c); }
    rows = Math.min(rows, Math.ceil(s.c.height / s.h) - row0); c.width = s.c.width; c.height = rows * s.h; c.getContext('2d').drawImage(s.c, 0, -row0 * s.h);
    const z = innerWidth / (shotW || innerWidth);
    Object.assign(c.style, { position: 'fixed', left: 0, top: 0, zIndex: 2147483647, width: c.width * z + 'px', height: c.height * z + 'px', display: 'block', background: '#000' });
    return { region: [0, 0, c.width, c.height], cell: [s.w, s.h], cols: s.cols, rows };
  }
  const hide = () => document.getElementById('__grid')?.remove();
  const grid = async (j0, ts, w, cols, crop = [0, 0, 1, 1], shotW) => { const s = await run({ j0, times: ts, limit: 38000, sheets: { z: { crop, w, cols } } }); return s.err ? s : { done: `${s.done}/${s.n}`, blank: s.blank, ...show('z', 0, 99, shotW) }; };
  return { ready, times, start: (o) => { if (S && !S.fin) S.stop = true; run(o); return 'started'; }, status: () => S, stop: () => { if (S) S.stop = true; }, show, hide, grid };
})();
'ok';
