// 場面のデータの点検: node check_data.mjs servers/<サーバー>/<場面>/data.js
import { pathToFileURL } from 'node:url';
import { resolve, dirname, join } from 'node:path';
import { existsSync } from 'node:fs';
import { madeOf } from './made.mjs';
import { linkEvents, clock } from '../assets/viewer/helpers.js';
const m = await import(pathToFileURL(resolve(process.argv[2]))), ids = new Set(m.ACTORS.map((a) => a.id)), MANY = process.argv.includes('--all') ? 1e9 : 12; // --all：不自然な動きを全部出す
const f = (t) => `${Math.floor(t / 3600)}:${String(Math.floor(t % 3600 / 60)).padStart(2, '0')}:${String(Math.round(t % 60)).padStart(2, '0')}`;
const LIM = { foot: 9, diver: 8, lying: 9, boat: 50, pboat: 50, car: 75, bike: 75, heli: 90 }, STATES = ['alive', 'down', 'dead', 'hospital', 'arrested', 'unknown'];
let bad = 0, n = 0; const odd = [], note = (who, t, u, v, what) => { const l = odd.at(-1); if (l && l.who === who && l.what === what && t - l.u < 10) { l.u = u; l.v = Math.max(l.v, v); } else odd.push({ who, t, u, v, what }); }; const ng = (...a) => { bad++; console.log('NG', ...a); };
for (const a of m.ACTORS) {
  const k = [...a.keys].sort((p, q) => p.t - q.t); n += k.length;
  if (!m.TEAMS.some((t) => t[0] === a.team)) ng(a.id, 'team が TEAMS に無い:', a.team);
  if (!a.states?.length) ng(a.id, 'states が空'); else for (const s of a.states) if (!STATES.includes(s.state)) ng(a.id, 'state:', s.state);
  for (const q of k) {
    if (q.with) { if (!ids.has(q.with) || q.with === a.id) ng(a.id, f(q.t), '同乗の相手がいない:', q.with); continue; }
    if ([q.t, ...(q.rel === 'YL' ? [q.fw, q.lt] : q.rel === 'Y' ? [q.dx, q.dy] : [q.x, q.y])].some((v) => !Number.isFinite(v)) || (q.z !== null && !Number.isFinite(q.z))) ng(a.id, f(q.t), '数字でない値', q);
    if (q.rel && !m.YACHT) ng(a.id, f(q.t), '船が無いのに船の座標');
  }
  for (let i = 1; i < k.length; i++) {
    const p = k[i - 1], q = k[i]; if (q.t === p.t) ng(a.id, f(q.t), '同じ時刻のキーが2つ');
    if (p.with || q.with || q.jump || p.rel !== q.rel || q.mode === 'gap' || p.mode === 'gap') continue;
    const d = q.rel === 'YL' ? Math.hypot(q.fw - p.fw, q.lt - p.lt) : q.rel === 'Y' ? Math.hypot(q.dx - p.dx, q.dy - p.dy) : Math.hypot(q.x - p.x, q.y - p.y);
    const v = Math.max(0, d - 1) / Math.max(0.1, q.t - p.t), lim = Math.max(LIM[p.mode] || 99, LIM[q.mode] || 99); if (v > lim * (p.mode === q.mode && ['car', 'bike', 'heli', 'boat'].includes(q.mode) ? 1.4 : 1)) ng(a.id, q.mode, f(p.t), '→', f(q.t), `速すぎる ${v.toFixed(0)}m/s`);
    else if (v > lim) note(a.name, p.t, q.t, v, '車の速さではない（点の読み違い？ 速度計と比べる）');
    else if (!q.rel && p.mode === q.mode && q.t - p.t >= 0.4) { // まちがいとは限らないが、見て確かめる所
      const w = Math.abs(q.z - p.z) / (q.t - p.t); if (q.mode === 'lying' && v > 2) note(a.name, p.t, q.t, v, '倒れたまま動く'); else if (q.mode !== 'heli' && p.z !== null && q.z !== null && w > 12) note(a.name, p.t, q.t, w, '高さが急に変わる');
    }
  }
}
if (odd.length) console.log(`注意 不自然な動き ${odd.length}か所（引きずる・坂なら良い。橋の下に落ちた、屋上に乗った、別の場所へ滑った、を疑う）:\n  ` + odd.slice(0, MANY).map((o) => `${o.who} ${f(o.t)}〜${f(o.u)} ${o.what}（最大 ${o.v.toFixed(0)}m/s）`).join('\n  ') + (odd.length > MANY ? `\n  ほか ${odd.length - MANY}` : ''));
{ // 同乗の輪（同じ時刻に、A が B に、B が A に乗っている）。時刻が違えば描ける
  const B = new Map(m.ACTORS.map((a) => [a.id, a])), on = (id, t) => { const K = B.get(id)?.keys || []; let w; for (const k of K) { if (k.t > t + 1e-6) break; w = k.with; } return w; }, seen = new Set();
  for (const a of m.ACTORS) for (const k of a.keys) if (k.with && !seen.has(a.id)) { const R = [a.id]; for (let w = k.with; w && !R.includes(w); w = on(w, k.t)) R.push(w); if (on(R.at(-1), k.t) === a.id) { seen.add(a.id); ng(a.id, f(k.t), '同じ時刻に、お互いに乗っている:', R.join(' ')); } }
}
for (const e of m.EVENTS) { for (const id of e.actors || []) if (!ids.has(id)) ng('出来事', f(e.t), 'いない人:', id); for (const q of [e.side || []].flat()) if (!m.TEAMS.some((t) => t[0] === q)) ng('出来事', f(e.t), 'side が TEAMS に無い:', q); if (e.t < m.SCENE.start || e.t > m.SCENE.end) ng('出来事', f(e.t), '範囲の外'); }
{ // だれがだれを倒したか
  const K = m.KILLS || [], who = new Map(m.ACTORS.map((a) => [a.id, a])); for (const [at, id, by, how, sure] of K) {
    if (!Number.isFinite(clock(at))) ng('KILLS', at, '時刻が読めない'); for (const q of [id, ...by]) if (!ids.has(q)) ng('KILLS', at, 'いない人:', q);
    for (const q of by) if (who.get(q)?.team === who.get(id)?.team) ng('KILLS', at, '同じ陣営どうし:', q, '→', id); if (!by.length || !how || !['確か', '推定'].includes(sure) || (by.length > 1 && sure === '確か')) ng('KILLS', at, '書き方:', id);
    if (!who.get(id)?.states.some((s) => s.state !== 'alive' && Math.abs(s.t - clock(at)) <= 3)) ng('KILLS', at, 'その時刻に倒れていない:', id);
    for (const q of by) { const st = who.get(q)?.states.filter((s) => s.t <= clock(at) - 4).at(-1); if (st && st.state !== 'alive') ng('KILLS', at, '倒した人が、もう倒れている:', q); }
  }
  for (const [at, id] of linkEvents(m)) ng('KILLS', at, '12秒以内に、その人のダウンの出来事が無い:', id);
}
if (m.HOLE && !m.HOLE.room) { // 地下のある場面
  const { UNDER } = await import(new URL('map.js', pathToFileURL(resolve(process.argv[2])))).catch((e) => { if (e.code !== 'ERR_MODULE_NOT_FOUND') throw e; console.log('地図データが無いので、地下の形は見ていない'); return { UNDER: true }; }); if (!UNDER) ng('HOLE があるのに、map.js に UNDER が無い');
  const loose = m.ACTORS.filter((a) => a.keys.some((k) => ['foot', 'car', 'bike', 'lying'].includes(k.mode) && Number.isFinite(k.z) && k.z < 24 && Math.hypot(k.x - m.HOLE.x, k.y - m.HOLE.y) < m.HOLE.r && !k.tight)).map((a) => a.id);
  if (loose.length) console.log('注意 地下にいるのに tight の無い点がある（通路に沿わせていないと壁を抜ける。floor.py check で数える）:', loose.join(' '));
}
for (const q of m.SKIPS || []) if (!(q[0] < q[1] && q[2] > 1)) ng('SKIPS', q);
{ // おまかせの台本（director.mjs の出力）
  const dir = dirname(resolve(process.argv[2])), P = existsSync(join(dir, 'plan.js')) ? await import(pathToFileURL(join(dir, 'plan.js'))) : {}, live = new Set(m.ACTORS.filter((a) => a.vod && !a.vod.locked).map((a) => a.id));
  for (const [k, L] of Object.entries(P.PLAN || {})) for (const [team, ...cuts] of L) for (const [t, id] of cuts) if (!live.has(id) || m.ACTORS.find((a) => a.id === id).team !== team) ng('plan.js', k, f(t), '窓に出せない人:', id);
  for (const [t, id] of Array.isArray(P.SHOTS) ? P.SHOTS : Object.values(P.SHOTS || {}).flat()) if (id !== '*' && !ids.has(id)) ng('plan.js の視点', f(t), 'いない人:', id);
  if (P.MADE && P.MADE !== madeOf(dir)) console.log('注意 plan.js を作った後に data.js か tracks.js が変わっている。director.mjs を実行し直す');
  if (!P.PLAN && live.size > 1) console.log('注意 plan.js が空。「おまかせ」を使うなら director.mjs を実行する');
}
const c = {}; for (const a of m.ACTORS) for (const k of a.keys) c[k.conf || '中'] = (c[k.conf || '中'] || 0) + 1;
console.log(`${m.ACTORS.length}人 ${n}キー ${m.EVENTS.length}件の出来事 確からしさ`, c, bad ? `問題 ${bad}件` : '問題なし'); process.exit(bad ? 1 : 0);
