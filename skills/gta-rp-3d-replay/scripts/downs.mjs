// だれが倒したかを調べる下ごしらえ: node downs.mjs <場面のフォルダ> [--r 150] [--cap] [h:mm:ss …]
// 倒れた人ごとに、近くにいた敵を近い順に出す（data.js と tracks.js ができた後に使う）。「済」は KILLS にもう書いてある物。配信を見られない敵には「配信なし」と付く。
// --cap  その人たちの画面を、倒れる8秒前〜2秒後まで1秒おきに切り出す仕事を build/cap/downs.js に書く。配信ページで丸ごと実行 → G.auto() → G.parts() → import_sheets.py（references/auto.md と同じ）
//        切り出した後は look.py ammo（弾の数字だけを並べる）→ look.py down（撃っていた人の画面を並べる）。時刻を付けると、その時刻に倒れた人だけ
import fs from 'node:fs'; import os from 'node:os'; import path from 'node:path'; import { execFileSync } from 'node:child_process'; import { fileURLToPath, pathToFileURL } from 'node:url';
const V = process.argv.slice(2), at = V.indexOf('--r'), R = at < 0 ? 150 : +V.splice(at, 2)[1], cap = V.includes('--cap'), [dir, ...only] = V.filter((v) => v !== '--cap'), here = fileURLToPath(new URL('.', import.meta.url));
const sec = (s) => s.split(':').reduce((a, v) => a * 60 + +v, 0), hms = (t) => [t / 3600 | 0, (t % 3600 / 60 | 0), Math.floor(t % 60)].map((v, i) => (i ? String(v).padStart(2, '0') : v)).join(':');
const D = await import(pathToFileURL(path.resolve(dir, 'data.js')).href), A = new Map(D.ACTORS.map((a) => [a.id, a])), tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'downs-'));
execFileSync(process.execPath, [path.join(here, 'bake.mjs'), dir, path.join(tmp, 'b.bin'), path.join(tmp, 'b.json')]);
const M = JSON.parse(fs.readFileSync(path.join(tmp, 'b.json'))), b = fs.readFileSync(path.join(tmp, 'b.bin')), F = new Float32Array(b.buffer, b.byteOffset, b.length / 4); fs.rmSync(tmp, { recursive: true });
const pos = (id, t) => { const o = (M.ids.indexOf(id) * M.n + Math.min(M.n - 1, Math.max(0, Math.round((t - M.t0) / M.dt)))) * 3; return F.slice(o, o + 3); }, live = (a) => a.vod && !a.vod.locked;
const state = (a, t) => a.states.filter((s) => s.t <= t).at(-1)?.state ?? 'alive', want = {}, W = only.map(sec);
const L = D.ACTORS.flatMap((a) => a.states.filter((s) => s.state === 'down').map((s) => [s.t, a])).filter(([t]) => t >= D.SCENE.start && t <= D.SCENE.end && (!W.length || W.some((w) => Math.abs(w - t) <= 3))).sort((p, q) => p[0] - q[0]);
for (const [t, a] of L) {
  const me = pos(a.id, t - 1), done = (D.KILLS ?? []).find((k) => k[1] === a.id && Math.abs(sec(k[0]) - t) <= 3);
  const E = D.ACTORS.filter((q) => q.team !== a.team && state(q, t - 4) === 'alive').map((q) => { const p = pos(q.id, t - 1); return [Math.hypot(p[0] - me[0], p[1] - me[1]), q, p]; }).filter((q) => q[0] < R).sort((p, q) => p[0] - q[0]);
  console.log(`${hms(t)} ${a.id} ${a.name}（${a.team}）${done ? `済 ${done[2].join('か')} ${done[3]} ${done[4]}` : ''}`); for (const [d, q] of E) console.log(`   ${d.toFixed(0).padStart(4)}m ${q.id} ${q.name}${live(q) ? '' : ' 配信なし'}`);
  if (!done || W.length) for (const q of [a, ...E.map((e) => e[1])]) if (live(q)) for (let s = -8; s <= 2; s++) (want[q.id] ??= new Set()).add(Math.round(t) + s);
}
if (cap) {
  const jobs = {}, times = {}; let n = 0; for (const [id, S] of Object.entries(want)) { const v = A.get(id).vod, T = [...S].sort((p, q) => p - q); times[id] = T; n += T.length; (jobs[v.id] ??= []).push({ name: `${id}-k`, j0: v.j0, times: T, sheets: { f: { crop: [0, 0, 1, 1], w: 640, cols: 8 } } }); }
  const out = path.join(dir, 'build/cap'); fs.mkdirSync(out, { recursive: true }); const kt = path.join(out, 'k_times.json'); fs.writeFileSync(kt, JSON.stringify({ ...(fs.existsSync(kt) ? JSON.parse(fs.readFileSync(kt)) : {}), ...times })); // 前に撮った人の時刻は残す
  fs.writeFileSync(path.join(out, 'downs.js'), fs.readFileSync(path.join(here, 'capture_inline.js'), 'utf8').trimEnd().replace(/'ok'$/, '') + `\nwindow.GJ=${JSON.stringify(jobs)};'ok'`);
  console.log(`${Object.keys(want).length}人 ${n}コマ → ${path.join(out, 'downs.js')}`); for (const id of Object.keys(want)) { const v = A.get(id).vod; console.log(`  ${id} ${A.get(id).name} ${v.platform} ${v.id}`); }
}
