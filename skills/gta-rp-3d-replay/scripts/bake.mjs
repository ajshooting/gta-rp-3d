// ビューアと同じ補間で、全員の動きを0.2秒おきに書き出す（floor.py check 用）: node bake.mjs <場面のフォルダ> <out.bin> <out.json>
// app.js の「const DT = 0.2」から「function actorAt(」の手前までを、そのまま動かしている。画面は要らない。
import fs from 'node:fs'; import path from 'node:path'; import { pathToFileURL } from 'node:url';
const [dir, bin, js] = process.argv.slice(2), VIEWER = new URL('../assets/viewer/', import.meta.url);
const D = await import(pathToFileURL(path.resolve(dir, 'data.js')).href), H = await import(new URL('helpers.js', VIEWER)), src = fs.readFileSync(new URL('app.js', VIEWER), 'utf8');
const a = src.indexOf('const DT = 0.2'), b = src.indexOf('function actorAt('), body = src.slice(a, b);
if (a < 0 || b < a) throw new Error('app.js の補間の部分が見つかりません');
const has = (n) => new RegExp(`(function|const|let) ${n}\\b`).test(body), names = Object.keys(H).filter((k) => !has(k));
let pre = has('clamp') || names.includes('clamp') ? '' : 'const clamp=(v,a,b)=>Math.min(b,Math.max(a,v));';
if (!has('segOf') && !names.includes('segOf')) pre += (/function segOf\([\s\S]*?\n}/.exec(src) || [''])[0];
// 高さが null（地面）の点は、床の点検から外れるように高い値にしておく
const r = new Function('SCENE', 'ACTORS', 'YACHT', 'groundZ', ...names, `${pre}\n${body}\nresolveTracks(); return { n: BN, dt: DT, t0: BT0 };`)(D.SCENE, D.ACTORS, D.YACHT ?? null, () => 1e4, ...names.map((k) => H[k]));
const modes = ['heli', 'foot', 'car', 'bike', 'lying', 'ride', 'gap', 'boat', 'pboat', 'diver', 'wreck'], out = new Float32Array(D.ACTORS.length * r.n * 3), mode = [];
D.ACTORS.forEach((q, n) => { for (let i = 0; i < r.n; i++) ['x', 'y', 'z'].forEach((c, k) => { out[(n * r.n + i) * 3 + k] = q.bk[c][i]; }); mode.push(Array.from(q.bk.seg, (s) => modes.indexOf(q.keys[s].mode))); });
fs.writeFileSync(bin, Buffer.from(out.buffer)); fs.writeFileSync(js, JSON.stringify({ ids: D.ACTORS.map((q) => q.id), ...r, modes, mode })); console.log(`${D.ACTORS.length}人 ${r.n}コマ（${r.dt}秒おき）`);
