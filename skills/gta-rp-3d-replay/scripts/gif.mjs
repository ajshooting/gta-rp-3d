// 場面の一部を、早送りの動く絵（.webp か .gif）にする（README やお知らせに貼る物）
//   node gif.mjs <リポジトリのフォルダ> <場面のid> <出力.webp> --from 0:28:30 --to 0:29:40 [--cam "…"] [--speed 5] [--fps 15] [--size 800x450] [--quality 18]
//   node gif.mjs … <出力.jpg> --sheet 12   12コマを1枚の絵に並べる。カメラの道筋はこれで決めてから、本番を撮る
//   --from・--to・--speed は「,」で並べられる。時刻が続いていれば速さだけが変わり（退屈な所を早送りする）、離れていればカットになる
//   --cam "時刻 x y z 距離 方位 見下ろし; …"   見る点（ゲームの座標）と、そこからカメラまでの距離・方位（東0・北90・南-90）・見下ろす角度。止まらずなめらかにつなぐ
//         最初と最後を同じ所にすると（方位は360°ちがってもよい）、くり返しの継ぎ目が分からない。--cam を省くと「視点おまかせ」
// 画面なしの Chrome で開き、自分の時計で1コマずつ進めて撮るので、PC の速さに左右されない。音は出さない
// 地図は公開用（map=flat）で開き、配信の窓は消す。配れない地図や、配信の画面は写らない
// カメラを動かすなら .webp。.gif は全部の画素が変わるたびに大きくなる。.gif と --sheet には ffmpeg が要る
// Chrome の場所が違うときは、環境変数 CHROME に実行ファイルを書く
import { spawn, execFileSync } from 'node:child_process'; import { createServer } from 'node:http'; import { tmpdir } from 'node:os';
import { mkdtempSync, readFileSync, writeFileSync, existsSync, rmSync, statSync } from 'node:fs'; import { join, resolve, extname, normalize } from 'node:path'; import { parseArgs } from 'node:util';
const text = (d) => ({ type: 'string', ...(d ? { default: d } : {}) }), { values: o, positionals: [root, scene, out] } = parseArgs({ allowPositionals: true, options: { from: text(), to: text(), cam: text(), sheet: text(), speed: text('5'), fps: text('15'), size: text('800x450'), quality: text('18') } });
if (!out || !o.from || !o.to) { console.log('使い方: node gif.mjs <リポジトリ> <場面のid> <出力.webp> --from 0:28:30 --to 0:29:40'); process.exit(2); }
const BIN = [process.env.CHROME, '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', 'C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome', '/usr/bin/chromium'].find((f) => f && existsSync(f));
if (!BIN) { console.log('NG Chrome が見つからない。環境変数 CHROME に場所を書く'); process.exit(2); }
const ROOT = resolve(root), server = JSON.parse(readFileSync(join(ROOT, 'catalog.json'), 'utf8')).servers.find((s) => s.scenes.some((q) => q.id === scene));
if (!server) { console.log('NG catalog.json に無い場面:', scene); process.exit(2); }

const sec = (t) => t.split(':').reduce((a, v) => a * 60 + +v, 0), list = (q) => q.split(','), fps = +o.fps, [w, h] = o.size.split('x').map(Number), webp = /\.webp$/i.test(out) && !o.sheet;
const segs = list(o.from).map((q, i) => ({ a: sec(q), z: sec(list(o.to)[i]), v: +(list(o.speed)[i] ?? list(o.speed)[0]) }));
const keys = o.cam?.split(';').map((q) => q.trim().split(/\s+/)).filter((q) => q.length === 7).map(([t, ...q]) => [sec(t), ...q.map(Number)]);
const shots = []; for (const g of segs) { const s = shots.at(-1); if (s && Math.abs(s.at(-1).z - g.a) < 0.01) s.push(g); else shots.push([g]); }

// 1つのカットの、コマごとの [時刻, x, y, z, 距離, 方位, 見下ろし]
function frames(s) {
  let len = 0; for (const g of s) { g.o = len; len += (g.z - g.a) / g.v; }
  const segAt = (u) => s.findLast((g) => u >= g.o) || s[0], raw = (u) => segAt(u).a + (u - segAt(u).o) * segAt(u).v, soft = s.length > 1 ? 0.6 : 0; // 速さの変わり目は、前後0.6秒でならす
  const T = Array.from({ length: Math.round(len * fps) }, (_, i) => { let q = 0; for (let k = -10; k <= 10; k++) q += raw(i / fps + k / 10 * soft); return q / 21; });
  if (!keys) return T.map((t) => [t]);
  const K = keys.filter(([t]) => t >= s[0].a && t <= s.at(-1).z).map(([t, ...q]) => { const g = s.findLast((e) => t >= e.a); return [g.o + (t - g.a) / g.v, ...q]; }), m = K.length - 1;
  if (m < 0) throw new Error('この時間の --cam が無い');
  if (!m) return T.map((t) => [t, ...K[0].slice(1)]);
  const gap = (i) => K[i + 1][0] - K[i][0], slope = (i, c) => (K[i + 1][c] - K[i][c]) / gap(i), ring = m > 1 && [1, 2, 3, 4, 6].every((c) => K[0][c] === K[m][c]) && (K[0][5] - K[m][5]) % 360 === 0;
  const tan = (i, c) => { const p = i ? i - 1 : ring ? m - 1 : -1, q = i < m ? i : ring ? 0 : -1; return p < 0 || q < 0 ? 0 : (slope(p, c) * gap(q) + slope(q, c) * gap(p)) / (gap(p) + gap(q)); };
  return T.map((t, f) => { const u = f / fps; let i = 0; while (i < m - 1 && K[i + 1][0] <= u) i++;
    const x = Math.min(1, Math.max(0, (u - K[i][0]) / gap(i))), a = x * x * (3 - 2 * x), b = x * (1 - x) ** 2 * gap(i), d = x * x * (x - 1) * gap(i);
    return [t, ...[1, 2, 3, 4, 5, 6].map((c) => K[i][c] * (1 - a) + K[i + 1][c] * a + b * tan(i, c) + d * tan(i + 1, c))]; });
}
// Chrome が撮った1枚ずつの WebP を、動く1つに詰める（ffmpeg に WebP が入っていないことが多いので、自分でやる）
function animate(imgs) {
  const u24 = (v) => Buffer.from([v & 255, v >> 8 & 255, v >> 16 & 255]), chunk = (id, b) => { const q = Buffer.alloc(8); q.write(id, 'latin1'); q.writeUInt32LE(b.length, 4); return Buffer.concat([q, b, Buffer.alloc(b.length % 2)]); };
  const pixels = (b) => { const r = []; for (let i = 12; i < b.length;) { const n = 8 + b.readUInt32LE(i + 4), e = i + n + n % 2; if (/^(ALPH|VP8 |VP8L)$/.test(b.toString('latin1', i, i + 4))) r.push(b.subarray(i, e)); i = e; } return Buffer.concat(r); };
  const size = Buffer.concat([u24(w - 1), u24(h - 1)]), ms = (i) => Math.round(i * 1000 / fps);
  const body = Buffer.concat([Buffer.from('WEBP'), chunk('VP8X', Buffer.concat([Buffer.from([2, 0, 0, 0]), size])), chunk('ANIM', Buffer.from([0, 0, 0, 255, 0, 0])), ...imgs.map((b, i) => chunk('ANMF', Buffer.concat([u24(0), u24(0), size, u24(ms(i + 1) - ms(i)), Buffer.from([2]), pixels(b)])))]);
  const head = Buffer.alloc(8); head.write('RIFF'); head.writeUInt32LE(body.length, 4); return Buffer.concat([head, body]);
}

const TYPE = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json' };
const web = createServer((q, r) => { let f = join(ROOT, normalize(decodeURIComponent(new URL(q.url, 'http://x').pathname))); if (/[\\/]$/.test(f)) f += 'index.html'; if (!existsSync(f)) { r.writeHead(404); r.end(); return; } r.writeHead(200, { 'content-type': TYPE[extname(f)] || 'application/octet-stream' }); r.end(readFileSync(f)); });
await new Promise((k) => web.listen(0, '127.0.0.1', k));
const tmp = mkdtempSync(join(tmpdir(), 'gta-gif-')), chrome = spawn(BIN, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${join(tmp, 'p')}`, '--mute-audio', '--no-first-run', '--hide-scrollbars', ...(process.platform === 'darwin' ? ['--use-angle=metal'] : []), 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
try {
  const ws = await new Promise((ok, ng) => { let s = ''; chrome.stderr.on('data', (d) => { s += d; const m = /ws:\/\/\S+/.exec(s); if (m) ok(m[0]); }); chrome.on('exit', () => ng(new Error(s))); });
  let tab; for (let i = 0; !tab && i < 40; i++) { tab = (await (await fetch(`http://127.0.0.1:${new URL(ws).port}/json`)).json()).find((q) => q.type === 'page'); if (!tab) await new Promise((k) => setTimeout(k, 100)); } // 起動してすぐは、ページがまだ無いことがある
  const c = new WebSocket(tab.webSocketDebuggerUrl); await new Promise((k) => { c.onopen = k; });
  let n = 0; const wait = new Map(), errs = [];
  c.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id) { const [ok, ng] = wait.get(d.id); wait.delete(d.id); d.error ? ng(new Error(d.error.message)) : ok(d.result); } else if (d.method === 'Runtime.exceptionThrown') errs.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text); };
  const cmd = (method, params = {}) => new Promise((ok, ng) => { wait.set(++n, [ok, ng]); c.send(JSON.stringify({ id: n, method, params })); });
  const run = async (code) => { const r = await cmd('Runtime.evaluate', { expression: `(async()=>{${code}})()`, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text); return r.result.value; };
  await cmd('Runtime.enable'); await cmd('Page.enable'); await cmd('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: false });
  await cmd('Page.navigate', { url: `http://127.0.0.1:${web.address().port}/viewer/?scene=${server.id}/${scene}&map=flat&mute` });
  for (let i = 0; !(await run('return !!window.vcr?.frame').catch(() => false)); i++) { if (i > 120) throw new Error('ビューアが開けない\n' + errs.join('\n')); await new Promise((k) => setTimeout(k, 250)); }
  // 部品を消して3Dだけを画面いっぱいにし、画面の時計を止めて、こちらから1コマずつ進める
  await run(`const s = document.createElement('style'); s.textContent = '#app>*:not(#main),#main>*:not(#stage),#tools,#selbar{display:none!important} #app,#main,#stage{display:block!important;position:fixed!important;inset:0!important;width:100vw!important;height:100vh!important} #clock{top:12px!important} #clock .tm{display:block!important}'; document.head.append(s);
    window.dispatchEvent(new Event('resize')); await new Promise((k) => setTimeout(k, 500)); window.requestAnimationFrame = () => 0; await new Promise((k) => setTimeout(k, 200)); vcr.setPlaying(false);
    let clk = performance.now(); window.step = (n, dt) => { for (let i = 0; i < n; i++) vcr.frame(clk += dt); }; vcr.seek(${segs[0].a}); step(2, 50); if (${!keys}) { vcr.setCam(true); window.aim = () => {}; return; }
    vcr.state.stem = false; for (const p of vcr.places) p.pin?.removeFromParent(); // 高さの線と輪・場所の柱は、寄ると手前にかぶる
    const P = vcr.camera.position.constructor, q = [...vcr.actorObjs.values()].find((q) => q.info && q.root.visible), ox = q.info.x - q.root.position.x, oy = q.info.y + q.root.position.z, R = Math.PI / 180;
    window.aim = (x, y, z, d, az, pi) => { const T = new P(x - ox, z, oy - y); vcr.ctl.lookAt(new P(T.x + d * Math.cos(pi * R) * Math.cos(az * R), T.y + d * Math.sin(pi * R), T.z - d * Math.cos(pi * R) * Math.sin(az * R)), T); vcr.ctl.snap(); };`);
  const all = shots.map(frames), every = o.sheet ? Math.ceil(all.flat().length / +o.sheet) : 1, imgs = []; let i = 0, k = 0;
  for (const S of all) {
    await run(`vcr.seek(${S[0][0]}); aim(${S[0].slice(1)}); step(60, 50);`);
    for (const [t, ...q] of S) {
      await run(`vcr.state.t = ${t}; aim(${q}); step(1, ${1000 / fps});`); if (i++ % every) continue;
      const b = Buffer.from((await cmd('Page.captureScreenshot', webp ? { format: 'webp', quality: +o.quality } : { format: 'png' })).data, 'base64'); if (webp) imgs.push(b); else writeFileSync(join(tmp, String(k).padStart(4, '0') + '.png'), b); k++;
    }
  }
  const src = join(tmp, '%04d.png'), ff = (...q) => execFileSync('ffmpeg', ['-v', 'error', '-y', ...q, resolve(out)], { stdio: 'inherit' });
  if (webp) writeFileSync(resolve(out), animate(imgs));
  else if (o.sheet) ff('-i', src, '-vf', `scale=640:-1,tile=3x${Math.ceil(k / 3)}:padding=4`, '-frames:v', '1', '-q:v', '4');
  else ff('-framerate', String(fps), '-i', src, '-vf', 'split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle', '-loop', '0');
  console.log(`${k}コマ ${(k * every / fps).toFixed(1)}秒 ${(statSync(resolve(out)).size / 1e6).toFixed(1)}MB → ${out}`); if (errs.length) console.log('ページのエラー:\n' + errs.join('\n')); c.close();
} finally { const gone = new Promise((k) => chrome.on('exit', k)); if (chrome.exitCode === null) { chrome.kill(); await gone; } web.close(); web.closeAllConnections?.(); rmSync(tmp, { recursive: true, force: true, maxRetries: 5 }); }
process.exit(0); // ページとのつながりが残って、終わらないことがある
