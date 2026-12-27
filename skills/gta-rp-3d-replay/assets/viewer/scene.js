// どの場面を開くか（?scene=サーバー/場面）を決めて、その場面のデータと地図を読む
// 場面のフォルダ servers/<サーバー>/<場面>/ に、data.js（だれが何をしたか）・tracks.js（測った経路）・map.js（使う地図）・plan.js（おまかせの台本）を置く
export const SCENE_ID = new URLSearchParams(location.search).get('scene') || '';
if (!/^[\w-]+\/[\w-]+$/.test(SCENE_ID)) { location.replace('../'); await new Promise(() => {}); } // 指定が無ければ、選ぶ画面へ
export const SCENE_DIR = new URL(`../servers/${SCENE_ID}/`, import.meta.url).href;
// GTA5 のデータから作った地図は配れないので、リポジトリには入れていない。無いときは、公開用の簡略版（map.flat.js。scripts/flat.py が作る）を使う。
// それも無い場面は、ある物（自作の店内など）だけ読み、地面は測った車の高さからおおまかに作る。?map=flat を付けると、手元でも公開用の見え方になる
export let NO_MAP = false;
const flat = () => import(SCENE_DIR + 'map.flat.js');
async function loadMap() {
  if (new URLSearchParams(location.search).get('map') === 'flat') return flat();
  try { return await import(SCENE_DIR + 'map.js'); } catch (e) {
    const src = await fetch(SCENE_DIR + 'map.js').then((r) => r.text()), out = {}, lack = [];
    for (const [, name, file] of src.matchAll(/^(?:import|export) \{ (\w+)[^}]*\} from '([^']+)'/gm)) await import(new URL(file, SCENE_DIR).href).then((q) => { out[name] = q[name]; }, () => lack.push(file));
    if (!lack.length) throw e; // 地図はそろっているのに読めない＝map.js の書き間違い
    if ((await fetch(SCENE_DIR + 'map.flat.js')).ok) return flat();
    console.warn(`地図データがありません（${lack.map((f) => f.split('maps/').pop()).join('、')}）。作り方は maps/README.md`);
    NO_MAP = true; return { ...out, MASK: out.MASK || await roughMask(), TERRAIN: out.TERRAIN || await roughGround(await import(SCENE_DIR + 'data.js')) };
  }
}
const pack = async (a) => { const z = new Uint8Array(await new Response(new Blob([a]).stream().pipeThrough(new CompressionStream('deflate-raw'))).arrayBuffer()); let s = ''; for (const v of z) s += String.fromCharCode(v); return btoa(s); };
async function roughMask() { // 陸と、西の海だけの、おおまかな区分（海岸は桟橋と土手道の付け根を結んだ線）
  const W = 802, H = 1052, C = 6, X0 = -2900, Y1 = 2808, a = new Uint8Array(W * H);
  for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) { const x = X0 + i * C, y = Y1 - j * C; a[j * W + i] = x < -1560 && y > -1500 && y < 100 && x + y < -2620 ? 0 : 2; }
  return { W, H, C, X0, Y1, b64: await pack(a) };
}
async function roughGround({ ACTORS, HOLE }) { // 車とバイクが通った所の高さを、近いほど強く混ぜる
  const W = 102, H = 133, C = 48, X0 = -2900, Y1 = 2808, low = new Map();
  for (const a of ACTORS) for (const k of a.keys) {
    if (!['car', 'bike'].includes(k.mode) || !Number.isFinite(k.z) || (HOLE && !HOLE.room && Math.hypot(k.x - HOLE.x, k.y - HOLE.y) < HOLE.r && k.z < 28)) continue;
    const id = Math.floor(k.x / C) * 1000 + Math.floor(k.y / C), q = low.get(id); if (!q || k.z < q[2]) low.set(id, [k.x, k.y, k.z]);
  }
  if (!low.size) return null;
  const P = [...low.values()], d = new Int16Array(W * H);
  for (let j = 0; j < H; j++) for (let i = 0, last = 0; i < W; i++) {
    let s = 0, w = 0; for (const [x, y, z] of P) { const q = 1 / ((x - X0 - i * C) ** 2 + (y - Y1 + j * C) ** 2 + 200) ** 1.5; s += z * q; w += q; }
    const v = Math.round((s / w - 0.8 + 20) * 2); d[j * W + i] = v - last; last = v;
  }
  return { W, H, C, X0, Y1, b64: await pack(d) };
}
const [d, m, p] = await Promise.all([import(SCENE_DIR + 'data.js'), loadMap(), import(SCENE_DIR + 'plan.js')]);
export const DATA = d;
export const { MASK, DETAIL = null, TERRAIN = null, ROOFS = null, BLOCKS = null, UNDER = null, ROOM = null, FLAT = false } = m; // MASK（地図の区分）だけは必ず要る。DETAIL は、街の中だけの細かい区分（色を塗るのに使う）。FLAT は、公開用の簡略版
export const { PLAN = null, SHOTS = null } = p;
