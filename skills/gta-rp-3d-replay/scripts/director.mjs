// おまかせ（自動切り替え）の台本づくり。「いつ・どの窓に・だれの配信を出すか」を前もって計算し、場面のフォルダの plan.js に書き出す。
//   node director.mjs <場面のフォルダ> [--show ふつう] [--dry]      --show: その早さの並びを全部見せる / --dry: 書き出さない
// 0) bake.mjs で全員の動きを書き出す（一時フォルダ。終わったら消す）
// 1) 各人の1秒ごとの見どころを点数にする（倒す・倒れる・撃ち合い・乗り物・近くの敵）
// 2) 「見どころの合計 − 切り替えの手間 − 同じ画面が続く飽き」がいちばん大きくなる並びを、窓ごとに動的計画法で選ぶ
// 手で直したいときは data.js に export const DIRECT = [{ id, t0, t1, w }]（その間、その人の点数に w を足す。引くなら負の数）
import fs from 'node:fs'; import os from 'node:os'; import path from 'node:path'; import { pathToFileURL, fileURLToPath } from 'node:url'; import { execFileSync } from 'node:child_process'; import { madeOf } from './made.mjs';
const args = process.argv.slice(2), VIEW = args[0], SHOW = args.includes('--show') ? args[args.indexOf('--show') + 1] : null, DRY = args.includes('--dry');
if (!VIEW || VIEW.startsWith('--')) { console.error('使い方: node director.mjs <場面のフォルダ> [--show ふつう] [--dry]'); process.exit(1); }
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'director-')), BAKE = path.join(TMP, 'b.json'); process.on('exit', () => fs.rmSync(TMP, { recursive: true, force: true }));
execFileSync(process.execPath, [path.join(path.dirname(fileURLToPath(import.meta.url)), 'bake.mjs'), VIEW, path.join(TMP, 'b.bin'), BAKE]);
const D = await import(pathToFileURL(path.resolve(VIEW, 'data.js')).href), { SCENE, TEAMS, ACTORS, EVENTS } = D, DIRECT = D.DIRECT || [];

const MIN_HOLD = 9, WINDOWS = 4;            // これより短くは切り替えない（秒）。Twitch は出てから3秒ほど読み込むので、見えている時間が5秒を割らないようにする
const LEAD = { youtube: 7, twitch: 10 };    // 山場の何秒前に切り替えるか（Twitch は読み込みの3秒を足す）
const AFTER = 6;                            // 山場のあと、何秒見せるか
const WEIGHT = { down: 9, attack: 9, shot: 5, clip: 5, info: 2.4 };
const TEMPO = { ゆったり: { cut: 38, bore: 95 }, ふつう: { cut: 25, bore: 55 }, こまめ: { cut: 13, bore: 26 } }; // cut=切り替えの手間 bore=飽きはじめる秒数

const M = JSON.parse(fs.readFileSync(BAKE)), buf = fs.readFileSync(BAKE.replace(/json$/, 'bin')), F = new Float32Array(buf.buffer, buf.byteOffset, buf.length / 4), ix = new Map(M.ids.map((k, n) => [k, n]));
const N = Math.ceil(SCENE.end - SCENE.start) + 1, T0 = SCENE.start;
const at = (a, t) => {
  if (t < a.keys[0].t - 0.01) return null;
  const n = ix.get(a.id), q = Math.round(1 / M.dt), i = Math.min(M.n - q - 1, Math.max(0, Math.round((t - M.t0) / M.dt))), g = (j, c) => F[(n * M.n + j) * 3 + c];
  let st = a.states[0]; for (const s of a.states) if (s.t <= t) st = s;
  return { x: g(i, 0), y: g(i, 1), z: g(i, 2) > 9e3 ? 30 : g(i, 2), mode: M.modes[M.mode[n][i]], state: st.state, sp: Math.hypot(g(i + q, 0) - g(i, 0), g(i + q, 1) - g(i, 1)) };
};
const pos = new Map(ACTORS.map((a) => [a.id, Array.from({ length: N }, (_, i) => at(a, T0 + i))])), nm = new Map(ACTORS.map((a) => [a.id, a]));
const seen = (p) => p && p.mode !== 'gap', up = (p) => seen(p) && p.state === 'alive', dist = (p, q) => Math.hypot(p.x - q.x, p.y - q.y, 2 * (p.z - q.z));

// ---- 1秒ごとの点数
const R = new Map(), heli = new Map(), hot = new Map(); // hot: 山場の時刻
for (const a of ACTORS) {
  if (!a.vod || a.vod.locked) continue;
  const r = new Float32Array(N), h = new Uint8Array(N), P = pos.get(a.id), foes = ACTORS.filter((b) => b.team !== a.team);
  for (let i = 0; i < N; i++) {
    const p = P[i];
    if (!seen(p)) { r[i] = -9; continue; }                                  // 画面がない・地図の外
    if (!up(p)) { r[i] = p.state === 'arrested' ? -2.2 : -3.5; continue; }  // 倒れたあとの画面は、ほかの人の観戦
    let v = 0, d = 1e9;
    if (p.mode === 'heli') { v += 0.7; h[i] = 1; } else if (p.mode === 'foot') v += Math.min(0.5, p.sp / 8); else v += 0.3 + Math.min(0.8, p.sp / 25);
    for (const b of foes) { const q = pos.get(b.id)[i]; if (up(q)) d = Math.min(d, dist(p, q)); }
    if (p.mode !== 'heli' && d < 45) v += 1.8 * (1 - d / 45);
    r[i] = v;
  }
  R.set(a.id, r); heli.set(a.id, h); hot.set(a.id, []);
}
const lead = (id) => LEAD[nm.get(id).vod.platform] || 8;
const add = (id, t0, t1, w) => { const r = R.get(id); if (r) for (let i = Math.max(0, Math.floor(t0 - T0)); i <= Math.min(N - 1, Math.ceil(t1 - T0)); i++) if (r[i] > -9) r[i] = Math.max(r[i], 0) + w; };
const mark = (t, id, w) => { if (!R.has(id)) return; add(id, t - lead(id), t + AFTER, w * 0.6); add(id, t - 3, t + 3, w * 0.8); if (w >= 4) hot.get(id).push([t, w]); };
for (const e of EVENTS) {
  const w = WEIGHT[e.type] || 2, ids = e.actors || [], i = Math.min(N - 1, Math.max(1, Math.round(e.t - T0)));
  for (const id of ids) mark(e.t, id, w);
  if (e.type === 'info' || e.type === 'clip') continue;
  // 相手側の画面も：倒れた人・撃ち合いの場所から近い敵を2人まで
  const c = e.at ? { x: e.at[0], y: e.at[1], z: e.at[2] } : ids.length && pos.get(ids[ids.length - 1])[i - 1]; if (!c) continue;
  for (const [team] of TEAMS) ACTORS.filter((a) => a.team === team && !ids.includes(a.id) && R.has(a.id) && up(pos.get(a.id)[i - 1])).map((a) => [dist(pos.get(a.id)[i - 1], c), a.id])
    .filter(([d]) => d < 60).sort((p, q) => p[0] - q[0]).slice(0, 2).forEach(([d, id]) => mark(e.t, id, w * 0.6 * (1 - d / 90)));
}
for (const q of DIRECT) add(q.id, q.t0, q.t1, q.w);
// 山場の直前に入る・直後に出るのを避ける
const inP = new Map(), outP = new Map();
for (const [id, H] of hot) {
  const a = new Float32Array(N + 1), b = new Float32Array(N + 1);
  for (const [t, w] of H) { const c = Math.round(t - T0), l = lead(id); for (let i = Math.max(0, c - l + 1); i <= Math.min(N, c + 1); i++) a[i] = Math.max(a[i], w * 4 * (i - c + l) / l); for (let i = Math.max(0, c - l); i <= Math.min(N, c + 4); i++) b[i] = Math.max(b[i], w * 4); }
  inP.set(id, a); outP.set(id, b);
}

// ---- 窓ごとの並び。V[p][i] = i秒目に p の画面が終わるときの最大値
function lane(ids, rate, others, { cut, bore, hold = MIN_HOLD }) {
  const K = ids.length, MAX = 300, NIL = new Float32Array(N + 1), ZERO = new Uint8Array(N);
  const S = ids.map((id) => { const s = new Float64Array(N + 1); for (let i = 0; i < N; i++) s[i + 1] = s[i] + rate(id, i); return s; }), H = ids.map((id) => { const s = new Float64Array(N + 1), h = heli.get(id) || ZERO; for (let i = 0; i < N; i++) s[i + 1] = s[i] + h[i]; return s; });
  const near = new Float32Array(N + 1); for (const L of others) for (const s of L) { const c = Math.round(s.t0 - T0); if (c > 0) for (let d = -4; d <= 4; d++) if (c + d >= 0 && c + d <= N) near[c + d] = Math.max(near[c + d], 12 - Math.abs(d) * 2); } // ほかの窓と同時に変わらない
  const V = ids.map(() => new Float64Array(N + 1).fill(-1e12)), B = ids.map(() => new Int32Array(N + 1)), W = ids.map(() => new Int16Array(N + 1)), top = new Array(N + 1); top[0] = [0, -1, 0, -1];
  for (let i = hold; i <= N; i++) {
    let a = -1e12, ai = -1, b = -1e12, bi = -1;
    for (let p = 0; p < K; p++) {
      let v = -1e12, vb = 0, vw = -1; const Sp = S[p], Hp = H[p], ip = inP.get(ids[p]) || NIL;
      for (let s = i - hold; s >= Math.max(0, i - MAX); s--) {
        const q = top[s]; if (!q) continue;
        const same = q[1] === p, from = same ? q[2] : q[0]; if (from < -1e11) continue;
        const len = i - s, over = Math.max(0, len - bore * (Hp[i] - Hp[s] > len / 2 ? 1.8 : 1)); // ヘリの画面は長めでよい
        const x = from + Sp[i] - Sp[s] - (s ? cut + near[s] + ip[s] : 0) - 0.02 * over * over;
        if (x > v) { v = x; vb = s; vw = same ? q[3] : q[1]; }
      }
      if (i < N) v -= (outP.get(ids[p]) || NIL)[i];
      V[p][i] = v; B[p][i] = vb; W[p][i] = vw;
      if (v > a) { b = a; bi = ai; a = v; ai = p; } else if (v > b) { b = v; bi = p; }
    }
    top[i] = [a, ai, b, bi];
  }
  const segs = []; let i = N, p = top[N][1];
  while (i > 0) { const s = B[p][i], q = W[p][i]; segs.unshift({ t0: T0 + s, t1: T0 + i, id: ids[p] }); i = s; p = q; }
  return segs;
}
// 窓の割り当て。配信のある陣営が2つなら2窓ずつ（上段と下段）。1つなら全部。人が足りない陣営の分は、ほかへ回す
const CAST = TEAMS.map(([team]) => [team, ACTORS.filter((a) => a.team === team && R.has(a.id)).length, 0]).filter((c, _, A) => c[1] > 1 || (c[1] && A.filter((q) => q[1] > 1).length < 2)).slice(0, WINDOWS); // 1人だけの陣営（救急隊など）は、2人以上の陣営が2つあれば窓を取らない
for (let k = 0; k < WINDOWS; k++) { const c = CAST.filter((c) => c[2] < c[1]).sort((p, q) => p[2] - q[2])[0]; if (c) c[2]++; }
function plan(tempo) {
  const out = [];
  for (const [team, , wins] of CAST) {
    const all = ACTORS.filter((a) => a.team === team && R.has(a.id)); if (all.length <= wins) { for (const a of all) out.push({ team, cuts: [{ t0: T0, t1: T0 + N, id: a.id }] }); continue; } // 窓の数しか人がいなければ、出しっぱなし
    const ids = ACTORS.filter((a) => a.team === team && R.has(a.id)).map((a) => a.id), L = Array.from({ length: wins }, () => []), extra = Object.fromEntries(ids.map((id) => [id, 0]));
    for (let round = 0; round < 12; round++) {
      for (let n = 0; n < L.length; n++) {
        const mates = L.filter((_, k) => k !== n), busy = new Map(ids.map((id) => [id, new Float32Array(N)]));
        for (const X of mates) for (const s of X) { // 同じ人を2つの窓に出さない。すぐ隣の2人もなるべく避ける
          for (let i = Math.max(0, s.t0 - T0 - 15); i < Math.min(N, s.t1 - T0 + 15); i++) busy.get(s.id)[i] += i >= s.t0 - T0 - 1 && i < s.t1 - T0 + 1 ? 1e4 : 2;
          for (const id of ids) if (id !== s.id) for (let i = s.t0 - T0; i < Math.min(N, s.t1 - T0); i++) { const p = pos.get(id)[i], q = pos.get(s.id)[i]; if (seen(p) && seen(q) && dist(p, q) < 12) busy.get(id)[i] += 0.4; }
        }
        L[n] = lane(ids, (id, i) => R.get(id)[i] + extra[id] - busy.get(id)[i], [...out.map((o) => o.cuts), ...mates], TEMPO[tempo]);
      }
      if (round > 9) continue; // 出番の少ない人に少し足して、解き直す
      const share = Object.fromEntries(ids.map((id) => [id, 0])); for (const X of L) for (const s of X) share[s.id] += s.t1 - s.t0;
      const avg = N * L.length / ids.length; for (const id of ids) extra[id] = Math.max(-0.9, Math.min(0.9, extra[id] + (0.3 / (1 + round * 0.35)) * Math.max(-2, 1 - share[id] / avg)));
    }
    for (const cuts of L) out.push({ team, cuts });
  }
  return out;
}

// ---- 3Dの視点：まわりにいる人の動きを足し合わせて、いちばん騒がしい場所の人を選ぶ。動きの少ない間は全体（'*'）
function shots() {
  const noise = new Map(ACTORS.map((a) => [a.id, new Float32Array(N)]));
  for (const a of ACTORS) for (let i = 0; i < N; i++) {
    const p = pos.get(a.id)[i]; if (!up(p)) continue; let v = p.mode === 'heli' ? 0.25 : p.mode === 'foot' ? Math.min(0.5, p.sp / 8) : 0.2 + Math.min(0.6, p.sp / 25), d = 1e9;
    if (p.mode !== 'heli') { for (const b of ACTORS) if (b.team !== a.team) { const q = pos.get(b.id)[i]; if (up(q)) d = Math.min(d, dist(p, q)); } if (d < 45) v += 1 - d / 45; }
    noise.get(a.id)[i] = v;
  }
  const boost = (id, t, w) => { const r = noise.get(id); for (let i = Math.max(0, Math.round(t - T0) - 6); i <= Math.min(N - 1, Math.round(t - T0) + 7); i++) r[i] += w; };
  for (const e of EVENTS) {
    const w = (WEIGHT[e.type] || 2) * 0.9, i = Math.min(N - 1, Math.max(1, Math.round(e.t - T0)));
    for (const id of e.actors || []) boost(id, e.t, w);
    if (e.at) for (const a of ACTORS) { const p = pos.get(a.id)[i]; if (up(p) && dist(p, { x: e.at[0], y: e.at[1], z: e.at[2] }) < 45) boost(a.id, e.t, w / 3); }
  }
  const ids = [...ACTORS.map((a) => a.id), '*'], area = new Map(ids.map((id) => [id, new Float32Array(N)]));
  for (let i = 0; i < N; i++) for (const a of ACTORS) {
    const p = pos.get(a.id)[i]; if (!seen(p)) { area.get(a.id)[i] = -9; continue; } let v = noise.get(a.id)[i] * 1.3;
    for (const b of ACTORS) if (b !== a) { const q = pos.get(b.id)[i]; if (seen(q)) { const d = dist(p, q); if (d < 90) v += noise.get(b.id)[i] * Math.exp(-d * d / 1800); } }
    area.get(a.id)[i] = Math.pow(v, 0.85);
  }
  area.get('*').fill(1.3);
  return { cuts: lane(ids, (id, i) => area.get(id)[i], [], { cut: 34, bore: 70, hold: 14 }), area };
}

// ---- 点検と書き出し
if (!R.size) console.log('並べられる配信（vod）のある人がいないので、おまかせは作らず、3Dの視点だけ作る');
const f = (t) => `${String(Math.floor(t % 3600 / 60)).padStart(2, '0')}:${String(Math.round(t % 60)).padStart(2, '0')}`, res = {};
for (const tempo of R.size ? Object.keys(TEMPO) : []) {
  if (SHOW && SHOW !== tempo && DRY) continue;
  const P = plan(tempo), len = P.flatMap((L) => L.cuts.map((s) => s.t1 - s.t0)).sort((a, b) => a - b), q = (r) => len[Math.floor(len.length * r)];
  const cuts = P.flatMap((L) => L.cuts.slice(1).map((s) => s.t0)).sort((a, b) => a - b), gap = cuts.slice(1).map((c, i) => c - cuts[i]), clash = P.some((L, i) => P.some((X, j) => j > i && L.cuts.some((s) => X.cuts.some((u) => u.id === s.id && u.t0 < s.t1 && s.t0 < u.t1))));
  console.log(`== ${tempo}  切り替え ${P.map((L) => L.cuts.length - 1).join('/')}回  1人が続く秒数 最短${len[0]} 下位10%${q(0.1)} 中央${q(0.5)} 上位10%${q(0.9)} 最長${len.at(-1)}  どこかの窓が変わる間隔 平均${Math.round((SCENE.end - SCENE.start) / Math.max(1, cuts.length))}秒  2秒以内に2窓 ${gap.filter((g) => g < 2).length}回  同じ人が2窓 ${clash ? 'あり' : 'なし'}`);
  const miss = [], ld = []; let n = 0;
  for (const e of EVENTS.filter((e) => e.type === 'down' || e.type === 'attack')) for (const id of e.actors || []) { if (!R.has(id)) continue; n++; const s = P.flatMap((L) => L.cuts).find((s) => s.id === id && e.t >= s.t0 && e.t < s.t1), g = s ? e.t - s.t0 : 0, z = s ? s.t1 - e.t : 0; if (g >= 5 && z >= 3) ld.push(g); else miss.push(`${f(e.t)} ${nm.get(id).name}${s ? `(${g}秒前〜${z}秒後)` : ''}`); }
  console.log(`   倒す・倒れる ${n}件のうち、5秒以上前から3秒後まで映る ${ld.length}件${miss.length ? `  外れ: ${miss.join('、')}` : ''}`);
  const sh = {}; let off = 0; for (const L of P) for (const s of L.cuts) { sh[s.id] = (sh[s.id] || 0) + s.t1 - s.t0; for (let i = s.t0 - T0; i < s.t1 - T0; i++) if (!seen(pos.get(s.id)[Math.min(N - 1, i)])) off++; }
  console.log(`   出番(分) ${[...R.keys()].map((id) => nm.get(id).name + ((sh[id] || 0) / 60).toFixed(1)).join(' ')}  画面のない人が映る ${off}秒`);
  if (SHOW === tempo) for (const L of P) console.log('  ', L.team, L.cuts.map((s) => `${f(s.t0)} ${nm.get(s.id).name}`).join(' | '));
  res[tempo] = P.map((L) => [L.team, ...L.cuts.map((s) => [s.t0, s.id])]);
}
const { cuts: CAM, area } = shots();
{ const len = CAM.map((s) => s.t1 - s.t0).sort((a, b) => a - b), sh = {}; for (const s of CAM) sh[s.id] = (sh[s.id] || 0) + s.t1 - s.t0;
  const inside = EVENTS.filter((e) => e.type !== 'info').filter((e) => { const s = CAM.find((s) => e.t >= s.t0 && e.t < s.t1), p = s.id !== '*' && pos.get(s.id)[Math.round(e.t - T0)], c = e.at ? { x: e.at[0], y: e.at[1], z: e.at[2] } : e.actors?.length && pos.get(e.actors.at(-1))[Math.max(0, Math.round(e.t - T0) - 1)]; return p && c && dist(p, c) < 70 && e.t - s.t0 >= 3; }).length;
  console.log(`== 3Dの視点  ${CAM.length}か所  続く秒数 最短${len[0]} 中央${len[len.length >> 1]} 最長${len.at(-1)}  全体を映す ${(sh['*'] || 0) / 60 | 0}分  撃ち合い・ダウン ${EVENTS.filter((e) => e.type !== 'info').length}件のうち3秒以上前から寄っている ${inside}件`);
  if (SHOW) console.log('  ', CAM.map((s) => `${f(s.t0)} ${s.id === '*' ? '全体' : nm.get(s.id).name}`).join(' | ')); }
if (!DRY) {
  fs.writeFileSync(path.join(VIEW, 'plan.js'), `// おまかせ（自動切り替え）の台本。director.mjs が作る。各行 = [陣営, [切り替える時刻, 人], …]。上から窓1〜4\nexport const MADE = '${madeOf(VIEW)}'; // 作ったときの data.js と tracks.js の印\nexport const PLAN = ${R.size ? `{\n${Object.entries(res).map(([k, P]) => `  '${k}': [\n${P.map((L) => '    ' + JSON.stringify(L)).join(',\n')},\n  ],`).join('\n')}\n}` : 'null'};\n// 3Dの視点。[切り替える時刻, 中心にする人（'*' は全体）]\nexport const SHOTS = ${JSON.stringify(CAM.map((s) => [s.t0, s.id]))};\n`);
  console.log('書き出し', path.join(VIEW, 'plan.js'), fs.statSync(path.join(VIEW, 'plan.js')).size, 'バイト');
}
