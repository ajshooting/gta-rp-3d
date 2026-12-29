// 場面の一部を、早送りの GIF にする（README やお知らせに貼る物）
//   node gif.mjs <リポジトリのフォルダ> <場面のid> <出力.gif> --from 0:28:30 --to 0:29:40 [--cam "…"] [--speed 5] [--fps 10] [--size 800x450] [--colors 128]
//   node gif.mjs … --sheet 12   12コマを1枚の絵に並べる（出力は .jpg）。構図はこれで決めてから、GIF にする
//   --cam "時刻 x y z 距離 方位 見下ろし; …"   見る点（ゲームの座標）と、そこからカメラまでの距離・方位（東0・北90・南-90）・見下ろす角度。間はなめらかにつなぐ。省くと「視点おまかせ」
// 画面なしの Chrome で開き、自分の時計で1コマずつ進めて撮るので、PC の速さに左右されない。音は出さない。ffmpeg が要る
// 地図は公開用（map=flat）で開き、配信の窓は消す。配れない地図や、配信の画面は写らない
// 大きさは、カメラが動いている長さで決まる（全部の画素が変わるため）。寄るのは1回だけにして、あとは止める
// Chrome の場所が違うときは、環境変数 CHROME に実行ファイルを書く
import { spawn, execFileSync } from 'node:child_process'; import { createServer } from 'node:http'; import { tmpdir } from 'node:os';
import { mkdtempSync, readFileSync, writeFileSync, existsSync, rmSync, statSync } from 'node:fs'; import { join, resolve, extname, normalize } from 'node:path'; import { parseArgs } from 'node:util';
const { values: o, positionals: [root, scene, out] } = parseArgs({ allowPositionals: true, options: { from: { type: 'string' }, to: { type: 'string' }, cam: { type: 'string' }, speed: { type: 'string', default: '5' }, fps: { type: 'string', default: '10' }, size: { type: 'string', default: '800x450' }, colors: { type: 'string', default: '128' }, sheet: { type: 'string' } } });
if (!out || !o.from || !o.to) { console.log('使い方: node gif.mjs <リポジトリ> <場面のid> <出力.gif> --from 0:28:30 --to 0:29:40'); process.exit(2); }
const BIN = [process.env.CHROME, '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', 'C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome', '/usr/bin/chromium'].find((f) => f && existsSync(f));
if (!BIN) { console.log('NG Chrome が見つからない。環境変数 CHROME に場所を書く'); process.exit(2); }
const ROOT = resolve(root), server = JSON.parse(readFileSync(join(ROOT, 'catalog.json'), 'utf8')).servers.find((s) => s.scenes.some((q) => q.id === scene));
if (!server) { console.log('NG catalog.json に無い場面:', scene); process.exit(2); }
const sec = (t) => t.split(':').reduce((a, v) => a * 60 + +v, 0), a = sec(o.from), z = sec(o.to), speed = +o.speed, fps = +o.fps, [w, h] = o.size.split('x').map(Number);
const cam = o.cam?.split(';').map((q) => q.trim().split(/\s+/)).filter((q) => q.length === 7).map(([t, ...q]) => [sec(t), ...q.map(Number)]);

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
    let clk = performance.now(); window.step = (n, dt) => { for (let i = 0; i < n; i++) vcr.frame(clk += dt); };
    const CAM = ${JSON.stringify(cam || null)}, P = vcr.camera.position.constructor; vcr.seek(${a}); step(2, 50); if (!CAM) { vcr.setCam(true); window.aim = () => {}; step(60, 50); return; }
    vcr.state.stem = false; for (const p of vcr.places) p.pin?.removeFromParent(); // 高さの線と輪・場所の柱は、寄ると手前にかぶる
    const q = [...vcr.actorObjs.values()].find((q) => q.info && q.root.visible), ox = q.info.x - q.root.position.x, oy = q.info.y + q.root.position.z, R = Math.PI / 180;
    window.aim = (t) => { let i = 0; while (i < CAM.length - 2 && CAM[i + 1][0] <= t) i++; const A = CAM[i], B = CAM[i + 1] || A; let u = B[0] > A[0] ? Math.min(1, Math.max(0, (t - A[0]) / (B[0] - A[0]))) : 0; u = u * u * (3 - 2 * u);
      const [x, y, h, d, az, pi] = [1, 2, 3, 4, 5, 6].map((k) => A[k] + (B[k] - A[k]) * u), T = new P(x - ox, h, oy - y); vcr.ctl.anim = null; vcr.ctl.lookAt(new P(T.x + d * Math.cos(pi * R) * Math.cos(az * R), T.y + d * Math.sin(pi * R), T.z - d * Math.cos(pi * R) * Math.sin(az * R)), T); };
    aim(${a}); step(40, 50);`);
  const total = Math.round((z - a) / speed * fps), every = o.sheet ? Math.ceil(total / +o.sheet) : 1; let k = 0;
  for (let i = 0; i < total; i++) {
    const t = a + i * speed / fps; await run(`vcr.state.t = ${t}; aim(${t}); step(1, ${1000 / fps});`); if (i % every) continue;
    writeFileSync(join(tmp, String(k++).padStart(4, '0') + '.png'), Buffer.from((await cmd('Page.captureScreenshot', { format: 'png' })).data, 'base64'));
  }
  const src = join(tmp, '%04d.png'), ff = (...q) => execFileSync('ffmpeg', ['-v', 'error', '-y', ...q, resolve(out)], { stdio: 'inherit' });
  if (o.sheet) ff('-i', src, '-vf', `scale=640:-1,tile=3x${Math.ceil(k / 3)}:padding=4`, '-frames:v', '1', '-q:v', '4');
  else ff('-framerate', String(fps), '-i', src, '-vf', `split[a][b];[a]palettegen=max_colors=${o.colors}:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle`, '-loop', '0');
  console.log(`${k}コマ ${(statSync(resolve(out)).size / 1e6).toFixed(1)}MB → ${out}`); if (errs.length) console.log('ページのエラー:\n' + errs.join('\n')); c.close();
} finally { const gone = new Promise((k) => chrome.on('exit', k)); if (chrome.exitCode === null) { chrome.kill(); await gone; } web.close(); web.closeAllConnections?.(); rmSync(tmp, { recursive: true, force: true, maxRetries: 5 }); }
