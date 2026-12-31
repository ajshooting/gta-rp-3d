import * as THREE from 'three';
import { CSS2DRenderer, CSS2DObject } from 'three/addons/renderers/CSS2DRenderer.js';
import { DATA, MASK, DETAIL, TERRAIN, ROOFS, BLOCKS, ROOM, PLAN, SHOTS, NO_MAP, FLAT } from './scene.js';
import { buildRoom, inRoom, roomFloors, roomHole, roomToWorld } from './room.js';
import { DECK_LABELS, samePost, linkEvents } from './helpers.js';
import { PIER } from './places.js';
import { VodPlayer, vodUrl, drainPool, probeTwitch } from './players.js';
import { CameraControls } from './controls.js';
import { loadUnder, buildUnder, underFloor, cutMaterial } from './under.js';
import { loadBlocks, blockGeometry } from './blocks.js';
// 場面ごとの違いはすべて場面のフォルダ（servers/<サーバー>/<場面>/）に置く。YACHT（船）と PLACES の各項目は、無ければ描かない
// 地図は map.js が選ぶ。TERRAIN（地面の高さ）・ROOFS（屋根の高さ）・BLOCKS（建物の形。あれば ROOFS より優先）・UNDER（地下の形）・ROOM（店内の形）は、無ければ使わない
const { SCENE, TEAMS, ACTORS, EVENTS, PHASES, CAMERAS, YACHT = null, PLACES = {}, ROSTER = [], ABOUT = '', PROPS = [], SKIPS = [] } = DATA;
const HOLE = DATA.HOLE || (ROOM ? roomHole(ROOM) : null); // 中を見せる円。地下（data.js の HOLE）か、店内（map.js の ROOM）
if (ROOM) PLACES.labels = [...(PLACES.labels || []), ...roomFloors(ROOM).flatMap((f) => (f.labels || []).map(([name, x, y], k) => { const [wx, wy] = roomToWorld(ROOM, x, y); return { id: `room${f.id}${k}`, name, x: wx, y: wy, z: ROOM.z + f.z + 2.4, under: true, near: ROOM.near || 110 }; }))];
ACTORS.forEach((a, i) => { a.css = `var(--c${i})`; }); // 画面の部品の色。中身は paintColors が入れる
EVENTS.sort((p, q) => p.t - q.t); // 一覧と「いま」の印は時刻順が前提
linkEvents(DATA); // どちらの陣営の出来事か（e.sides）と、だれがだれを倒したか（e.kills）

{
// ---------------------------------------------------------------- helpers
const O = SCENE.origin;
const V = (x, y, z = 0) => new THREE.Vector3(x - O.x, z, -(y - O.y));
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
const fmt = (t) => { t = Math.max(0, Math.floor(t + 1e-6)); const h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), s = t % 60; return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`; };
const hash = (a, b) => { const s = Math.sin(a * 127.1 + b * 311.7) * 43758.5453; return s - Math.floor(s); };
// 配信を埋め込めるページか。手元（localhost）か https なら埋め込める（Twitch は、localhost のほかは https が要る）。claude.ai のアーティファクトだけは外のプレーヤーを出せない
const EMBED = /^(localhost|127\.0\.0\.1|\[::1\])$/.test(location.hostname) || (location.protocol === 'https:' && !/(^|\.)(claude\.ai|claudeusercontent\.com)$/.test(location.hostname));
const STATE_JA = { alive: '生存', down: 'ダウン', dead: '死亡（撃墜）', hospital: '病院', arrested: '逮捕・連行', unknown: '不明' };
const MODE_JA = { heli: 'ヘリ', foot: '徒歩', lying: '倒れている', boat: 'ボート', pboat: '警察ボート（奪取）', car: '車', bike: 'バイク', diver: '水中', wreck: '墜落', ride: '同乗', gap: '位置不明' };
const ico = (n) => `<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`; // 絵は index.html の symbol
const SHORT = { down: 'ダウン', dead: '死亡', hospital: '病院', arrested: '逮捕' };

// COMPACT：スマホ・タブレットの置き方（index.html の @media と同じ幅）。QUIET：指で使う端末。音を出したままだと配信が始まらない（iPhone）ので、消音で始める
const COMPACT = matchMedia('(max-width:1150px)'), LAND = matchMedia('(orientation:landscape)'), QUIET = matchMedia('(pointer:coarse)').matches;
if (/iP(hone|od)/.test(navigator.userAgent)) document.querySelector('meta[name=viewport]').content += ',maximum-scale=1'; // iPhone は、一覧から選ぶたびに画面が拡大されるので止める（指での拡大はできる）

const state = { t: SCENE.focus, playing: false, speed: 4, sel: null, follow: false, trail: true, stem: true, big: true, duo: false, night: !!SCENE.sky, cut: false, clear: true, under: !!HOLE, auto: true };

// ---------------------------------------------------------------- renderer / scene
const stage = $('stage'), view = $('view'); // view＝3Dの絵と名札を重ねた面。回転・ズーム・クリックはすべてここで受ける
const renderer = new THREE.WebGLRenderer({ antialias: true, logarithmicDepthBuffer: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
view.prepend(renderer.domElement);
const labelR = new CSS2DRenderer();
labelR.domElement.style.position = 'absolute';
labelR.domElement.style.inset = '0';
labelR.domElement.style.pointerEvents = 'none';
$('labels').appendChild(labelR.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(45, 1, 1, 30000);

const hemi = new THREE.HemisphereLight(0xcfe3ff, 0x3b3226, 1.0);
const sun = new THREE.DirectionalLight(0xfff1dc, 2.0);
sun.position.set(-1800, 2400, 1200);
const fill = new THREE.DirectionalLight(0x9fc2ff, 0.35);
fill.position.set(1500, 800, -1500);
scene.add(hemi, sun, fill);
scene.fog = new THREE.Fog(0x9db7cf, 3500, 13000);

function resize() {
  const r = stage.getBoundingClientRect();
  renderer.setSize(r.width, r.height);
  labelR.setSize(r.width, r.height);
  camera.aspect = r.width / Math.max(1, r.height);
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(stage);

// ---------------------------------------------------------------- terrain from mask
const { W, H, C, X0, Y1 } = MASK;
let cls, hgt, landBlur;
const lbAt = (i, j) => landBlur[clamp(Math.floor(j), 0, H - 1) * W + clamp(Math.floor(i), 0, W - 1)];
let terr;
async function decodeTerrain() {
  if (!TERRAIN) return;
  const bin = Uint8Array.from(atob(TERRAIN.b64), (c) => c.charCodeAt(0));
  const d = new Int16Array(await new Response(new Blob([bin]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer());
  terr = new Float32Array(TERRAIN.W * TERRAIN.H);
  for (let j = 0; j < TERRAIN.H; j++) { let v = 0; for (let i = 0; i < TERRAIN.W; i++) { v += d[j * TERRAIN.W + i]; terr[j * TERRAIN.W + i] = v / 2 - 20; } }
}
function terrainAt(x, y) {
  const T = TERRAIN, fi = clamp((x - T.X0) / T.C, 0, T.W - 1.001), fj = clamp((T.Y1 - y) / T.C, 0, T.H - 1.001), i = Math.floor(fi), j = Math.floor(fj), u = fi - i, v = fj - j, k = j * T.W + i;
  return (terr[k] * (1 - u) + terr[k + 1] * u) * (1 - v) + (terr[k + T.W] * (1 - u) + terr[k + T.W + 1] * u) * v;
}
let roof, blocks;
async function decodeRoofs() { // 0=建物なし 1=高さ不明 それ以外=(高さ+20)*2
  if (BLOCKS) { blocks = await loadBlocks(BLOCKS); return; }
  if (!ROOFS) return;
  const bin = Uint8Array.from(atob(ROOFS.b64), (c) => c.charCodeAt(0)), w = ROOFS.W, h = ROOFS.H;
  const d = new Int16Array(await new Response(new Blob([bin]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer());
  for (let j = 0; j < h; j++) for (let i = 1, k = j * w + 1; i < w; i++, k++) d[k] += d[k - 1];
  roof = d;
}
async function decodeMask(D = MASK) {
  const bin = Uint8Array.from(atob(D.b64), (c) => c.charCodeAt(0));
  const ds = new Blob([bin]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
  return new Uint8Array(await new Response(ds).arrayBuffer());
}
function boxBlur(src, r) {
  const tmp = new Float32Array(W * H), out = new Float32Array(W * H);
  for (let j = 0; j < H; j++) {
    let acc = 0; const row = j * W;
    for (let i = -r; i <= r; i++) acc += src[row + clamp(i, 0, W - 1)];
    for (let i = 0; i < W; i++) { tmp[row + i] = acc / (2 * r + 1); acc += src[row + clamp(i + r + 1, 0, W - 1)] - src[row + clamp(i - r, 0, W - 1)]; }
  }
  for (let i = 0; i < W; i++) {
    let acc = 0;
    for (let j = -r; j <= r; j++) acc += tmp[clamp(j, 0, H - 1) * W + i];
    for (let j = 0; j < H; j++) { out[j * W + i] = acc / (2 * r + 1); acc += tmp[clamp(j + r + 1, 0, H - 1) * W + i] - tmp[clamp(j - r, 0, H - 1) * W + i]; }
  }
  return out;
}
const cellX = (i) => X0 + (i + 0.5) * C;
const cellY = (j) => Y1 - (j + 0.5) * C;
function buildHeights() {
  const land = new Float32Array(W * H), green = new Float32Array(W * H);
  for (let k = 0; k < W * H; k++) { land[k] = cls[k] ? 1 : 0; green[k] = cls[k] === 3 ? 1 : 0; }
  const lb = boxBlur(land, 8), gb = boxBlur(green, 4);
  landBlur = lb;
  const h = new Float32Array(W * H);
  const TZ = terrainAt, inland = (x, y) => [[0, 0], [24, 0], [-24, 0], [0, 24], [0, -24]].every(([a, b]) => TZ(x + a, y + b) > 3); // 川や湖（海面より高い所の水）。海ぎわのがけと間違えないよう、まわりの高さも見る
  for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) {
    const k = j * W + i, x = cellX(i), y = cellY(j), c = cls[k];
    let v;
    if (terr && (c > 1 || c === 0 && inland(x, y))) { h[k] = TZ(x, y); continue; }
    if (c === 0) v = -2.5 - 20 * Math.pow(1 - lb[k], 1.4);
    else if (c === 1) v = Math.max(0.6 + 2.8 * smooth(0.35, 0.95, lb[k]), terr ? TZ(x, y) : 0); // 砂は、浜辺だけでなく内陸の砂漠にもある
    else if (lb[k] < 0.42 && x < -1500) v = 7.5; // 桟橋などの海上構造
    else {
      v = 5 + 30 * smooth(-1650, -150, x);
      if (x < -1330 && y > -770) v += clamp((y + 770) * 0.34, 0, 160) * gb[k] * (0.8 + 0.2 * Math.sin(x / 70) * Math.cos(y / 55));
      else if (y > -100) v += clamp((y + 100) * 0.2, 0, 60) * gb[k];
    }
    h[k] = v;
  }
  // 計器で高さが分かっている場所に、まわりの地面を合わせる
  for (const g of PLACES.ground || []) for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) {
    const k = j * W + i; if (!cls[k] || cls[k] === 1) continue;
    const w = 1 - smooth(0.35, 1, Math.hypot(cellX(i) - g.x, cellY(j) - g.y) / g.r); h[k] += (g.z - h[k]) * w * smooth(0.4, 0.75, lb[k]);
  }
  return boxBlur(h, 1);
}
function heightAt(x, y) {
  const fi = (x - X0) / C - 0.5, fj = (Y1 - y) / C - 0.5;
  if (fi < 0 || fj < 0 || fi > W - 1 || fj > H - 1) return -22;
  const i = Math.floor(fi), j = Math.floor(fj), u = fi - i, v = fj - j;
  const i1 = Math.min(W - 1, i + 1), j1 = Math.min(H - 1, j + 1);
  return (hgt[j * W + i] * (1 - u) + hgt[j * W + i1] * u) * (1 - v) + (hgt[j1 * W + i] * (1 - u) + hgt[j1 * W + i1] * u) * v;
}
const groundZ = (x, y) => Math.max(0, heightAt(x, y), x < -1640 && (pierDist(x, y) < 12 || (Math.abs(x - PIER.end.x) < 27 && Math.abs(y - PIER.end.y) < 27)) ? PIER.z : 0);
// 地下を見ているあいだ、穴の中では「地面」を地下の床にする（カメラの下限や、回転の中心に使う）
const inShop = (x, y) => HOLE?.room && Math.hypot(x - HOLE.x, y - HOLE.y) < HOLE.r; // 店のまわり。坂に建つ店では、1階でも地面の高さの記録より低いことがあるので、地下かどうかは店の1階の床で決める
const inHole = (x, y) => HOLE && !HOLE.room && state.under && Math.hypot(x - HOLE.x, y - HOLE.y) < HOLE.r;
const holeUni = { value: HOLE ? new THREE.Vector4(HOLE.x - O.x, -(HOLE.y - O.y), HOLE.r, 1) : new THREE.Vector4(0, 0, 0, 0) };
let underObj = null, ghosts = [];
function applyUnder() { holeUni.value.w = state.under ? 1 : 0; if (underObj) underObj.visible = state.under; for (const m of ghosts) m.visible = state.under; for (const p of places) if (p.under) p.o.visible = state.under; }
function pierDist(x, y) {
  const pts = [...PIER.line, PIER.end]; let best = 1e9;
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i], b = pts[i + 1], dx = b.x - a.x, dy = b.y - a.y, l2 = dx * dx + dy * dy;
    const u = clamp(((x - a.x) * dx + (y - a.y) * dy) / l2, 0, 1);
    best = Math.min(best, Math.hypot(x - a.x - u * dx, y - a.y - u * dy));
  }
  return best;
}

let terrainMat, waterMat, bldMat, bldUniform = { value: 0 };
function landColor(c, n, z) { // 地図の区分 → 色。n = 少しだけ変えるむら、z = 高さ
  if (c === 0) { const dd = clamp(-z / 22, 0, 1); return z > 2 ? [0.11, 0.36, 0.5] : [0.22 - 0.16 * dd, 0.42 - 0.22 * dd, 0.46 - 0.16 * dd]; }
  if (c === 1) return [0.86 + n, 0.77 + n, 0.55 + n];
  if (c === 3) { const hh = clamp(z / 150, 0, 1); return [0.33 - 0.08 * hh + n, 0.5 - 0.1 * hh + n, 0.27 - 0.05 * hh + n]; }
  return c === 4 ? [0.2, 0.215, 0.24] : c === 5 ? [0.4 + n, 0.41 + n, 0.43 + n] : [0.55 + n, 0.56 + n, 0.58 + n];
}
// 街灯の無い広い舗装（滑走路など）は光らせない
const roadGlow = (x, y) => { let g = 1; for (const u of PLACES.unlit || []) g = Math.min(g, smooth(0.9, 1.1, Math.hypot(x - u.x, y - u.y) / u.r)); return g; };
let detail = null; // 街の中の細かい区分 DETAIL を塗った絵（色と、道の明かり）。地面の材質に withDetail で重ねる
async function buildDetail() {
  if (!DETAIL) return;
  const D = DETAIL, q = await decodeMask(D), d = new Uint8Array(D.W * D.H * 4);
  for (let j = 0, k = 0, p = 0; j < D.H; j++) for (let i = 0; i < D.W; i++, k++, p += 4) {
    const c = q[k], x = D.X0 + (i + 0.5) * D.C, y = D.Y1 - (j + 0.5) * D.C, col = landColor(c, hash(i, j) * 0.05 - 0.025, c === 0 || c === 3 ? heightAt(x, y) : 0);
    d[p] = col[0] * 255; d[p + 1] = col[1] * 255; d[p + 2] = col[2] * 255; d[p + 3] = c === 4 ? 255 * roadGlow(x, y) : 0;
  }
  const t = new THREE.DataTexture(d, D.W, D.H); t.colorSpace = THREE.SRGBColorSpace; t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true; t.anisotropy = renderer.capabilities.getMaxAnisotropy(); t.needsUpdate = true;
  detail = { t, at: new THREE.Vector4((D.X0 - X0) / (W * C), (Y1 - D.Y1) / (H * C), W * C / (D.W * D.C), H * C / (D.H * D.C)), px: new THREE.Vector2(0.5 / D.W, 0.5 / D.H) };
}
function withDetail(mat, road) { // road = 道の明かりを足す（夜の地面）。足さないなら、その色のまま光らせる
  if (!detail) return mat;
  mat.onBeforeCompile = (sh) => {
    sh.uniforms.uDet = { value: detail.t }; sh.uniforms.uDetAt = { value: detail.at }; sh.uniforms.uDetPx = { value: detail.px };
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform sampler2D uDet; uniform vec4 uDetAt; uniform vec2 uDetPx; vec4 det; float inDet;')
      .replace('#include <map_fragment>', `vec2 du = (vec2(vMapUv.x, 1.0 - vMapUv.y) - uDetAt.xy) * uDetAt.zw;
        inDet = step(0.0, du.x) * step(du.x, 1.0) * step(0.0, du.y) * step(du.y, 1.0);
        det = (texture2D(uDet, du + uDetPx) + texture2D(uDet, du - uDetPx) + texture2D(uDet, du + uDetPx * vec2(1.0, -1.0)) + texture2D(uDet, du + uDetPx * vec2(-1.0, 1.0))) * 0.25; // マスの角をならす
        diffuseColor *= mix(texture2D(map, vMapUv), vec4(det.rgb, 1.0), inDet);`)
      .replace('#include <emissivemap_fragment>', `totalEmissiveRadiance *= mix(texture2D(emissiveMap, vEmissiveMapUv).rgb, ${road ? 'det.a * vec3(1.0, 0.305, 0.045)' : 'det.rgb'}, inDet);`);
  };
  mat.customProgramCacheKey = () => 'detail' + road; return mat;
}
function buildTerrain() {
  // 地表テクスチャ（自作配色）
  const S = 2, cv = document.createElement('canvas'); cv.width = W * S; cv.height = H * S;
  const g = cv.getContext('2d'), img = g.createImageData(W * S, H * S), d = img.data;
  const em = document.createElement('canvas'); em.width = W * S; em.height = H * S;
  const ge = em.getContext('2d'), eimg = ge.createImageData(W * S, H * S), ed = eimg.data;
  for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) {
    const k = j * W + i, c = cls[k], n = hash(i, j) * 0.08 - 0.04, z = hgt[k];
    const col = landColor(c, n, z), glow = c === 4 ? roadGlow(cellX(i), cellY(j)) : 0;
    for (let dy = 0; dy < S; dy++) for (let dx = 0; dx < S; dx++) {
      const p = ((j * S + dy) * W * S + i * S + dx) * 4;
      d[p] = col[0] * 255; d[p + 1] = col[1] * 255; d[p + 2] = col[2] * 255; d[p + 3] = 255;
      ed[p] = glow * 255; ed[p + 1] = glow * 150; ed[p + 2] = glow * 60; ed[p + 3] = 255;
    }
  }
  g.putImageData(img, 0, 0); ge.putImageData(eimg, 0, 0);
  // 6mメッシュのギザギザを少しだけならす
  const F = DETAIL && W * H * 16 > 16e6 ? 1 : 2, cv2 = document.createElement('canvas'); cv2.width = W * S * F; cv2.height = H * S * F; // スマホでは、1600万画素を超える絵が出ない。街の中は DETAIL が塗るので、まわりは粗くてよい
  const g2 = cv2.getContext('2d'); g2.imageSmoothingEnabled = true; g2.filter = 'blur(1.6px)'; g2.drawImage(cv, 0, 0, cv2.width, cv2.height);
  const tex = new THREE.CanvasTexture(cv2); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = renderer.capabilities.getMaxAnisotropy();
  const etex = new THREE.CanvasTexture(em); etex.colorSpace = THREE.SRGBColorSpace;
  const geo = new THREE.PlaneGeometry(W * C, H * C, W / 2, H / 2);
  geo.rotateX(-Math.PI / 2);
  const xc = X0 + W * C / 2, yc = Y1 - H * C / 2;
  const pos = geo.attributes.position;
  for (let k = 0; k < pos.count; k++) {
    const gx = xc + pos.getX(k), gy = yc - pos.getZ(k);
    pos.setY(k, heightAt(gx, gy));
  }
  geo.computeVertexNormals();
  terrainMat = withDetail(new THREE.MeshStandardMaterial({ map: tex, roughness: 0.95, metalness: 0, emissiveMap: etex, emissive: new THREE.Color(0xffffff), emissiveIntensity: 0 }), true);
  const mesh = new THREE.Mesh(geo, terrainMat);
  mesh.position.copy(V(xc, yc, 0));
  scene.add(mesh);
  if (HOLE && (!HOLE.room || HOLE.pit)) {
    const pit = HOLE.pit && (([x, y]) => { const a = -ROOM.rot * Math.PI / 180, p = V(x, y, 0); return { x: p.x, y: p.z, w: HOLE.pit.w, h: HOLE.pit.h, c: Math.cos(a), s: Math.sin(a) }; })(roomToWorld(ROOM, HOLE.pit.x, HOLE.pit.y)); // 地下のある店は、その真上の地面だけをうすくする
    const gm = withDetail(new THREE.MeshStandardMaterial({ map: tex, roughness: 1, transparent: true, opacity: pit ? 0.3 : 0.09, depthWrite: false, emissiveMap: tex, emissive: 0xffffff, emissiveIntensity: 0.12 }), false);
    gm.userData.kind = 'T'; terrainMat.userData.kind = 'T'; cutMaterial(terrainMat, holeUni, false, false, pit); cutMaterial(gm, holeUni, true, false, pit);
    const ghost = new THREE.Mesh(geo, gm); ghost.position.copy(mesh.position); ghost.renderOrder = 6; scene.add(ghost); ghosts.push(ghost);
  }
  // 地図の外側の海底
  const outer = new THREE.Mesh(new THREE.PlaneGeometry(40000, 40000).rotateX(-Math.PI / 2), new THREE.MeshStandardMaterial({ color: 0x0c2a3a, roughness: 1 }));
  outer.position.y = -24; scene.add(outer);
  // 海面
  waterMat = new THREE.MeshStandardMaterial({ color: 0x1a6f95, transparent: true, opacity: 0.8, roughness: 0.18, metalness: 0.25, depthWrite: false });
  const water = new THREE.Mesh(new THREE.PlaneGeometry(40000, 40000).rotateX(-Math.PI / 2), waterMat);
  water.renderOrder = 2; scene.add(water);
}

// 屋根の高さが分かっている街：同じ高さの所を1つの箱にまとめる。場面の近くは3m、遠くは6mの細かさ
function roofBoxes() {
  const { W: RW, H: RH, C: RC, X0: RX, Y1: RY } = ROOFS, out = [], used = new Uint8Array(RW * RH), near = SCENE.detail || 420;
  const cx = (O.x - RX) / RC, cy = (RY - O.y) / RC, rad = near / RC, close = (i, j) => (i - cx) ** 2 + (j - cy) ** 2 < rad * rad;
  for (let j = 0; j + 1 < RH; j += 2) for (let i = 0; i + 1 < RW; i += 2) { // 遠くは2×2マスを1つの高さにそろえる
    if (close(i, j)) continue;
    const ks = [j * RW + i, j * RW + i + 1, (j + 1) * RW + i, (j + 1) * RW + i + 1], v = ks.map((k) => roof[k]).filter(Boolean).sort((p, q) => p - q), z = v.length < 2 ? 0 : v[v.length >> 1];
    for (const k of ks) roof[k] = z;
  }
  for (let j = 0; j < RH; j++) for (let i = 0; i < RW; i++) {
    const k = j * RW + i, z = roof[k]; if (!z || used[k]) continue;
    const ok = (q) => roof[q] && !used[q] && (roof[q] > 1) === (z > 1) && Math.abs(roof[q] - z) <= 2;
    let w = 1, h = 1; while (w < 24 && i + w < RW && ok(k + w)) w++;
    grow: while (h < 24 && j + h < RH) { for (let q = 0; q < w; q++) if (!ok((j + h) * RW + i + q)) break grow; h++; }
    let top = 0; for (let b = 0; b < h; b++) for (let q = 0; q < w; q++) { const n = (j + b) * RW + i + q; used[n] = 1; top += roof[n]; }
    const x = RX + (i + w / 2) * RC, y = RY - (j + h / 2) * RC, g = heightAt(x, y), base = g - 4;
    top = z > 1 ? top / (w * h) / 2 - 20 : g + (pierDist(x, y) < 50 ? 4 : 6); if (top < g + 2.5) top = g + 2.5;
    const q = hash(Math.floor(x / 54), Math.floor(y / 54)), tone = 0.6 + 0.3 * hash(Math.floor(x / 54) + Math.round(top / 7), Math.floor(y / 54));
    out.push({ x, y, base, ht: top - base, w: w * RC, d: h * RC, col: [tone * (0.96 + 0.06 * q), tone * 0.97, tone * (0.99 - 0.07 * q)] });
  }
  return out;
}
// 高さの分からない街：地図の「建物」の所に、場所ごとの作りものの高さで建てる
function madeUpBoxes() {
  const used = new Uint8Array(W * H), rects = [];
  for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) {
    const k = j * W + i; if (cls[k] !== 5 || used[k]) continue;
    let w = 1; while (i + w < W && w < 9 && cls[k + w] === 5 && !used[k + w]) w++;
    let h = 1;
    outer: while (j + h < H && h < 9) { for (let q = 0; q < w; q++) { const kk = (j + h) * W + i + q; if (cls[kk] !== 5 || used[kk]) break outer; } h++; }
    for (let a = 0; a < h; a++) for (let q = 0; q < w; q++) used[(j + a) * W + i + q] = 1;
    rects.push([i, j, w, h]);
  }
  return rects.map(([i, j, w, h]) => {
    const x = X0 + (i + w / 2) * C, y = Y1 - (j + h / 2) * C, r = hash(Math.floor(x / 48), Math.floor(y / 48)), r2 = hash(i, j);
    let ht; // 中心街だけ高く、東と南の工業地帯・港は低くする
    if (y < -1250 && x > -900) ht = 5 + 8 * r;
    else if (x > 620) ht = 6 + 10 * r;
    else if (x > -400 && x < 330 && y < -450 && y > -1060) ht = 30 + 150 * r * r;
    else if (x > -1000) ht = 10 + 42 * Math.pow(r, 1.5);
    else if (y > -300 && x > -1400) ht = 9 + 26 * r;
    else ht = 7 + 26 * r * r + (r2 > 0.985 ? 70 : 0);
    if (Math.hypot(x + 75, y + 818) < 70) ht = 245;
    if (w * h <= 2) ht = Math.min(ht, 12);
    if (lbAt(i + w / 2, j + h / 2) < 0.45 || pierDist(x, y) < 50) ht = Math.min(ht, 9); // 桟橋の上の建物
    const base = heightAt(x, y) - 1.5;
    const tone = 0.62 + 0.3 * hash(i * 3.1, j * 1.7);
    return { x, y, base, ht, w: w * C - 1.2, d: h * C - 1.2, col: [tone * (0.97 + 0.05 * r), tone * 0.97, tone * (0.93 + 0.08 * r2)] };
  });
}
// 「建物を透かす」：建物をすべて半透明にして、中や裏の人・道・軌跡を見せる。1画素の中の点を一部だけ塗る方法なので、
// 重なった建物が濁らず、並べ替えも要らない。近くは人が見えるように薄く、遠くは街の形が残るように濃くする。画素を細かく分けられない環境では、点々で透かす
// 濃さは 0.25 刻みにする（間の値は、面に点々の模様が出る）。近くと遠くの切り替えは、54m四方ごとに 450〜850m のどこかで行う（境目が輪に見えないように）
const CLEAR = 0.5, CLEAR_FAR = 0.75, clearMats = [], fine = renderer.getContext().getParameter(renderer.getContext().SAMPLES) > 1;
function applyClear() { for (const m of clearMats) { m.opacity = state.clear ? CLEAR : 1; m.alphaToCoverage = state.clear && fine; m.alphaHash = state.clear && !fine; m.needsUpdate = true; } }
function buildBuildings() {
  const boxes = blocks ? [] : roof ? roofBoxes() : madeUpBoxes();
  // 建物ごとに少しずつ色を変える（同じ棟は同じ色で、段ごとに少しだけ濃淡をつける）
  const geo = blocks ? blockGeometry(blocks, V, heightAt, (b, z) => { const q = hash(b.id, 7), tone = 0.62 + 0.24 * hash(b.id, 3) + 0.07 * hash(b.id, Math.round(z / 3)); return [tone * (0.96 + 0.06 * q), tone * 0.97, tone * (0.99 - 0.07 * q), 1]; }) : new THREE.BoxGeometry(1, 1, 1);
  bldMat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.8, metalness: 0.05, vertexColors: !!blocks }); if (blocks) bldMat.defines.BLOCKS = bldMat.defines.HAS_BLD = ''; clearMats.push(bldMat);
  bldMat.onBeforeCompile = (sh) => {
    sh.uniforms.uNight = bldUniform;
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vWPos; varying vec3 vNrm; varying float vFar;\n#ifdef BLOCKS\nattribute vec3 aBld;\n#endif')
      .replace('#include <project_vertex>', `#include <project_vertex>
        vec4 wp4 = vec4(transformed, 1.0);
        #ifdef USE_INSTANCING
          wp4 = instanceMatrix * wp4;
          vNrm = normalize(mat3(modelMatrix) * mat3(instanceMatrix) * objectNormal);
          vec2 tile = floor(instanceMatrix[3].xz / 54.0);
        #else
          vNrm = normalize(mat3(modelMatrix) * objectNormal);
          vec2 tile = floor(aBld.xz / 54.0);
        #endif
        vFar = step(450.0 + 400.0 * fract(sin(dot(tile, vec2(127.1, 311.7))) * 43758.5453), distance(cameraPosition.xz, (tile + 0.5) * 54.0) + max(0.0, cameraPosition.y - 100.0) * 0.5);
        vWPos = (modelMatrix * wp4).xyz;`);
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform float uNight; varying vec3 vWPos; varying vec3 vNrm; varying float vFar;')
      .replace('#include <map_fragment>', `#include <map_fragment>
        float side = 1.0 - step(0.5, abs(vNrm.y));
        float gx = dot(vWPos.xz, normalize(vec2(vNrm.z, -vNrm.x) + 1e-5)); // 壁に沿った長さ（斜めの壁でも窓が並ぶ）
        vec2 gc = vec2(gx, vWPos.y) / vec2(4.2, 3.6);
        vec2 ff = fract(gc);
        float win = side * step(0.16, ff.x) * step(ff.x, 0.84) * step(0.28, ff.y) * step(ff.y, 0.82);
        float rnd = fract(sin(dot(floor(gc) + floor(vWPos.xz / 40.0), vec2(12.9898, 78.233))) * 43758.5453);
        diffuseColor.rgb *= 1.0 - 0.28 * win;
        if (vFar > 0.5) diffuseColor.a = float(${CLEAR_FAR});`)
      .replace('#include <emissivemap_fragment>', `#include <emissivemap_fragment>
        totalEmissiveRadiance += uNight * win * step(0.52, rnd) * vec3(1.0, 0.7, 0.36) * (0.55 + 0.45 * rnd);`);
  };
  const mesh = blocks ? new THREE.Mesh(geo, bldMat) : new THREE.InstancedMesh(geo, bldMat, boxes.length);
  const m = new THREE.Matrix4(), col = new THREE.Color();
  boxes.forEach((b, n) => { mesh.setMatrixAt(n, m.makeScale(b.w, b.ht, b.d).setPosition(V(b.x, b.y, b.base + b.ht / 2))); mesh.setColorAt(n, col.setRGB(...b.col)); });
  scene.add(mesh);
  if (HOLE) {
    // 穴の中の建物は、うすい影だけ残す
    const gm = new THREE.MeshBasicMaterial({ color: 0x9fb4d0, transparent: true, opacity: 0.035, depthWrite: false });
    gm.userData.kind = 'B'; bldMat.userData.kind = 'B'; cutMaterial(bldMat, holeUni, false, !HOLE.room); cutMaterial(gm, holeUni, true, !HOLE.room);
    if (blocks) gm.defines = { BLOCKS: '' };
    const ghost = blocks ? new THREE.Mesh(geo, gm) : new THREE.InstancedMesh(geo, gm, boxes.length); if (!blocks) ghost.instanceMatrix = mesh.instanceMatrix; ghost.renderOrder = 7; scene.add(ghost); ghosts.push(ghost);
  }
}

// ---------------------------------------------------------------- landmarks (自作の簡易モデル)
const M = (c, o = {}) => new THREE.MeshStandardMaterial({ color: c, roughness: 0.7, metalness: 0.05, ...o });
function segBox(a, b, z, wdt, thick, mat) {
  const pa = V(a.x, a.y, z), pb = V(b.x, b.y, z), len = pa.distanceTo(pb);
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(len, thick, wdt), mat);
  mesh.position.copy(pa).add(pb).multiplyScalar(0.5);
  mesh.rotation.y = -Math.atan2(pb.z - pa.z, pb.x - pa.x);
  scene.add(mesh); return mesh;
}
let ferris;
const places = []; // 地名の札（名札の配置で、遠いときの間引きに使う）
const placeHtml = (name) => esc(name).replace(/（.*）$/, (m) => `<span>${m}</span>`);
function buildLandmarks() {
  const deck = M(0x8a7a66), con = M(0xc9c3b6), white = M(0xf2f2ee);
  for (let i = 0; i < PIER.line.length - 1; i++) segBox(PIER.line[i], PIER.line[i + 1], PIER.z - 1, 24, 2, deck);
  const pe = new THREE.Mesh(new THREE.BoxGeometry(54, 2, 54), deck); pe.position.copy(V(PIER.end.x, PIER.end.y, PIER.z - 1)); scene.add(pe);
  // 観覧車
  ferris = new THREE.Group();
  const ring = new THREE.Mesh(new THREE.TorusGeometry(30, 0.9, 8, 48), M(0xff4d6d, { emissive: 0x330000 }));
  ferris.add(ring);
  for (let k = 0; k < 12; k++) {
    const a = k / 12 * Math.PI * 2;
    const sp = new THREE.Mesh(new THREE.CylinderGeometry(0.25, 0.25, 30), M(0xe8e8e8)); sp.position.set(Math.cos(a) * 15, Math.sin(a) * 15, 0); sp.rotation.z = a - Math.PI / 2; ferris.add(sp);
    const gd = new THREE.Mesh(new THREE.BoxGeometry(2.6, 2.6, 2.6), M([0xffd166, 0x4cc9f0, 0xf72585][k % 3])); gd.position.set(Math.cos(a) * 30, Math.sin(a) * 30, 0); ferris.add(gd);
  }
  const fp = V(PIER.ferris.x, PIER.ferris.y, PIER.z + 33);
  ferris.position.copy(fp); ferris.rotation.y = -Math.atan2(-(PIER.line[2].y - PIER.line[0].y), PIER.line[2].x - PIER.line[0].x);
  scene.add(ferris);
  const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.8, 1.4, 34), M(0xd0d0d0)); leg.position.copy(V(PIER.ferris.x, PIER.ferris.y, PIER.z + 17)); scene.add(leg);

  // 屋上にヘリが降りる高い建物など（z=屋上の高さ）
  const wall = M(0xd9d4c8), rim2 = M(0x8d8a84); clearMats.push(wall, rim2);
  for (const hq of PLACES.towers || []) {
  const hb = new THREE.Mesh(new THREE.BoxGeometry(hq.w || 92, hq.z, hq.d || 62), wall); hb.position.copy(V(hq.x, hq.y, hq.z / 2)); scene.add(hb);
  const hr = new THREE.Mesh(new THREE.BoxGeometry((hq.w || 92) + 2, 1.2, (hq.d || 62) + 2), rim2); hr.position.copy(V(hq.x, hq.y, hq.z - 0.6)); scene.add(hr);
  }

  // ドーム島
  const I = PLACES.domeIsland;
  if (I) {
  const plat = new THREE.Mesh(new THREE.CylinderGeometry(I.r, I.r + 6, 8, 64), con); plat.position.copy(V(I.x, I.y, 0)); scene.add(plat);
  const rim = new THREE.Mesh(new THREE.TorusGeometry(I.r - 4, 1.2, 6, 64).rotateX(Math.PI / 2), M(0xf4efe4)); rim.position.copy(V(I.x, I.y, 4.4)); scene.add(rim);
  const domeGeo = new THREE.SphereGeometry(I.domeR, 48, 18, 0, Math.PI * 2, 0, Math.PI / 2);
  const dome = new THREE.Mesh(domeGeo, new THREE.MeshStandardMaterial({ color: 0x9fd0ff, transparent: true, opacity: 0.42, roughness: 0.08, metalness: 0.7, depthWrite: false }));
  dome.scale.y = 0.56; dome.position.copy(V(I.x, I.y, 4)); dome.renderOrder = 3; scene.add(dome);
  const frame = new THREE.Mesh(domeGeo, new THREE.MeshBasicMaterial({ color: 0xdff1ff, wireframe: true, transparent: true, opacity: 0.22 }));
  frame.scale.y = 0.56; frame.position.copy(dome.position); scene.add(frame);
  const floor = new THREE.Mesh(new THREE.CircleGeometry(I.domeR - 4, 48).rotateX(-Math.PI / 2), M(0x4f7d45)); floor.position.copy(V(I.x, I.y, 4.2)); scene.add(floor);
  }
  const G = PLACES.garden;
  if (G) {
  const gar = new THREE.Mesh(new THREE.CylinderGeometry(G.r, G.r + 5, 8, 48), M(0x5d8f47)); gar.position.copy(V(G.x, G.y, 0)); scene.add(gar);
  const treeG = new THREE.ConeGeometry(5, 14, 7), trunkG = new THREE.CylinderGeometry(0.7, 0.9, 4);
  const tm = M(0x2f6b34), trm = M(0x6b4a2b);
  for (let k = 0; k < 46; k++) {
    const a = hash(k, 3) * Math.PI * 2, rr = Math.sqrt(hash(k, 7)) * (G.r - 10);
    const x = G.x + Math.cos(a) * rr, y = G.y + Math.sin(a) * rr, s = 0.7 + hash(k, 11) * 0.8;
    const tr = new THREE.Mesh(treeG, tm); tr.scale.setScalar(s); tr.position.copy(V(x, y, 4 + 4 * s + 7 * s)); scene.add(tr);
    const tk = new THREE.Mesh(trunkG, trm); tk.position.copy(V(x, y, 6)); scene.add(tk);
  }
  }
  // 土手道（海上の橋）
  const cw = PLACES.causeway || [];
  for (let i = 0; i < cw.length - 1; i++) {
    segBox(cw[i], cw[i + 1], 5, 13, 1.6, con);
    const a = cw[i], b = cw[i + 1], n = Math.floor(Math.hypot(b.x - a.x, b.y - a.y) / 34);
    for (let q = 1; q < n; q++) {
      const x = a.x + (b.x - a.x) * q / n, y = a.y + (b.y - a.y) * q / n;
      const p = new THREE.Mesh(new THREE.CylinderGeometry(1.1, 1.1, 22), con); p.position.copy(V(x, y, -6)); scene.add(p);
    }
  }
  const cd = PLACES.causewayDeck;
  if (cd) {
  const dk = new THREE.Mesh(new THREE.BoxGeometry(46, 2, 96), con); dk.rotation.y = -0.38; dk.position.copy(V(cd.x, cd.y, 5)); scene.add(dk);
  const hs = new THREE.Mesh(new THREE.BoxGeometry(14, 7, 10), white); hs.position.copy(V(cd.x + 6, cd.y + 8, 9.5)); scene.add(hs);
  }

  // 地名ラベル
  for (const p of PLACES.labels || []) {
    const el = document.createElement('div'); el.className = 'plc'; el.innerHTML = placeHtml(p.name);
    const o = new CSS2DObject(el); places.push({ el, o, id: p.id, under: !!p.under, near: p.near || 0, rim: !p.under && inShop(p.x, p.y) }); if (p.under) el.classList.add('und'); o.position.copy(V(p.x, p.y, p.z + 6)); scene.add(o);
    const pin = new THREE.Mesh(new THREE.CylinderGeometry(0.6, 0.6, 14), M(0xffffff, { emissive: 0x444444 }));
    pin.position.copy(V(p.x, p.y, p.z - 1)); if (!p.under) { scene.add(pin); places.at(-1).pin = pin; }
  }
}

// 小物（配信の景色を見て作った目印。PROPS = { kind, x, y, rot 度（東=0・反時計回り）, ... }）
// 動く物は keys = [[時刻, x, y, z, rot, 前のめり 度], ...]（間はまっすぐつなぐ）。from・to は、見せる時刻の範囲
const movers = [];
function buildProps(parent) {
  const B = (w, h, d, c, o) => new THREE.Mesh(new THREE.BoxGeometry(w, h, d), M(c, o));
  const make = {
    toilet: () => { const g = new THREE.Group(), b = B(1.5, 2.5, 1.5, 0x2f6b45), r = B(1.65, 0.25, 1.65, 0x4f8d63); b.position.y = 1.25; r.position.y = 2.6; g.add(b, r); return g; },
    cutter: () => { // 掘削機の円盤（さび色）
      const g = new THREE.Group(), m = M(0x8a4a2a, { metalness: 0.4, roughness: 0.8 }), R = 5.2, d = new THREE.Mesh(new THREE.CylinderGeometry(R, R, 0.9, 40).rotateZ(Math.PI / 2), m); d.position.y = R + 0.2; g.add(d);
      const rim = new THREE.Mesh(new THREE.TorusGeometry(R, 0.45, 8, 40).rotateY(Math.PI / 2), M(0x5c3220)); rim.position.y = R + 0.2; g.add(rim);
      for (let k = 0; k < 6; k++) { const s = B(0.5, R * 1.9, 0.7, 0x5c3220); s.position.set(0.5, R + 0.2, 0); s.rotation.x = k * Math.PI / 6; g.add(s); } return g; },
    truck: (p) => { const g = new THREE.Group(), b = B(6, 2.8, 2.5, p.color || 0x7a4a22), c = B(2, 2.1, 2.3, p.cab || 0xcab58a); b.position.set(-1, 2.1, 0); c.position.set(3.1, 1.6, 0); g.add(b, c); return g; },
    wood: () => { const g = new THREE.Group(); for (let k = 0; k < 4; k++) { const b = B(4, 0.3, 1.2 - k * 0.15, 0xc9a56b); b.position.y = 0.2 + k * 0.32; g.add(b); } return g; },
    barrier: () => { const b = B(3, 0.95, 0.5, 0xb6402a); b.position.y = 0.5; const g = new THREE.Group(); g.add(b); return g; },
    car: (p) => carModel(false, p.color), police: () => carModel(true),
    pad: (p) => { // 物が置いてあって「歩ける床」に入っていない地面
      const sh = new THREE.Shape(p.pts.map(([x, y]) => new THREE.Vector2(x - p.x, y - p.y)));
      const g = new THREE.Group(), f = new THREE.Mesh(new THREE.ShapeGeometry(sh).rotateX(-Math.PI / 2), M(0x6e4f35, { side: THREE.DoubleSide })); f.position.y = -0.12; g.add(f); return g; },
    crane: () => { // 港の青いクレーン
      const g = new THREE.Group(), c = 0x3f7f95; for (const x of [-8, 8]) for (const z of [-6, 6]) { const l = B(1.2, 34, 1.2, c); l.position.set(x, 17, z); g.add(l); }
      const b = B(58, 2, 3, c), t = B(18, 1.6, 13, c), u = B(2, 14, 2, c); b.position.set(12, 34, 0); t.position.y = 24; u.position.set(-4, 41, 0); g.add(b, t, u); return g; },
    box: (p) => { const g = new THREE.Group(), n = p.n || 2; for (let k = 0; k < n; k++) { const b = B(12, 2.6, 2.4, [0xb4552e, 0x2f6f8f, 0xc79a3a, 0x7b8790][(k + (p.c || 0)) % 4]); b.position.y = 1.3 + k * 2.6; g.add(b); } return g; },
    jet: (p) => { // 貨物機（rot = 機首の向き。後ろの扉を下ろした姿）。胴体の上半分は透かして、貨物室の床（地面から p.floor m）にいる人が見えるようにする
      const g = new THREE.Group(), R = 4.4, F = p.floor ?? 3, H = F + 2, W = M(0xd8d5ce, { side: THREE.DoubleSide }), C = M(p.color || 0xd97b22, { side: THREE.DoubleSide }), X = M(0xd8d5ce, { transparent: true, opacity: 0.16, side: THREE.DoubleSide, depthWrite: false }), D = M(0x4a4d52);
      const add = (geo, mat, x = 0, y = 0, z = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); g.add(m); return m; }, half = (r0, r1, len, up) => new THREE.CylinderGeometry(r0, r1, len, 24, 1, true, up ? 0 : Math.PI, Math.PI).rotateZ(Math.PI / 2);
      const flat = (pts, d) => new THREE.ExtrudeGeometry(new THREE.Shape(pts.map(([x, y]) => new THREE.Vector2(x, y))), { depth: d, bevelEnabled: false });
      add(half(R, R, 44, false), W, 0, H); add(half(R, R, 44, true), X, 0, H); add(new THREE.SphereGeometry(R, 24, 16, 0, Math.PI).rotateY(Math.PI / 2).scale(2.1, 1, 1), W, 22, H);
      const tail = new THREE.CylinderGeometry(R, 0.9, 22, 24, 1, true).rotateZ(-Math.PI / 2), q = tail.attributes.position; for (let i = 0; i < q.count; i++) { const k = (11 - q.getX(i)) / 22; q.setY(i, q.getY(i) + k * (R - 0.9)); } tail.computeVertexNormals(); add(tail, X, -33, H); // しっぽへ向けて、下側がせり上がる
      add(new THREE.BoxGeometry(44, 0.3, 6.6), D, 0, F - 0.15); const a = Math.atan2(F, 13), ramp = add(new THREE.BoxGeometry(Math.hypot(F, 13), 0.3, 5.6), D, -28.5, F / 2 - 0.15); ramp.rotation.z = a;
      for (const s of [1, -1]) {
        const w = add(flat([[9, 0], [-1, 0], [-15, 34], [-11.5, 34]], 0.8).rotateX(Math.PI / 2), W, 2, H + R - 0.4, 0); if (s < 0) w.scale.z = -1; // 主翼
        const t = add(flat([[4, 0], [-3, 0], [-9, 12], [-6, 12]], 0.4).rotateX(Math.PI / 2), C, -38, H + R - 0.6, 0); if (s < 0) t.scale.z = -1; // 水平尾翼
        for (const [x, z] of [[4, 12], [-3, 22]]) add(new THREE.CylinderGeometry(1.5, 1.2, 5, 16).rotateZ(-Math.PI / 2), M(0x8d9196), x, H + R - 2.4, s * z);
        add(new THREE.BoxGeometry(9, 2, 1.2), D, -2, 1, s * 3.6);
      }
      add(flat([[5, 0], [-5, 0], [-14, 15], [-8, 15]], 0.6), C, -36, H + R - 0.8, -0.3); add(new THREE.BoxGeometry(2, 2, 1), D, 20, 1, 0); return g; },
    deck: (p) => { // 橋・高架（pts = 中心線の [x, y, 路面の高さ]、w = 幅）。支柱の間隔は目安
      const g = new THREE.Group(), Q = p.pts, h = p.w / 2, side = [[-h, -1.4], [-h, 1], [-h + 0.5, 1], [-h + 0.5, 0], [h - 0.5, 0], [h - 0.5, 1], [h, 1], [h, -1.4]], n = side.length, v = [], ix = [];
      Q.forEach(([x, y, z], i) => { const a = Q[Math.max(0, i - 1)], b = Q[Math.min(Q.length - 1, i + 1)], l = Math.hypot(b[0] - a[0], b[1] - a[1]), nx = -(b[1] - a[1]) / l, ny = (b[0] - a[0]) / l; for (const [s, u] of side) v.push(x + nx * s - p.x, z - 0.15 + u, -(y + ny * s - p.y)); });
      for (let i = 0; i < Q.length - 1; i++) for (let k = 0; k < n; k++) { const a = i * n + k, b = i * n + (k + 1) % n; ix.push(a, a + n, b, b, a + n, b + n); }
      let geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.Float32BufferAttribute(v, 3)); geo.setIndex(ix); geo = geo.toNonIndexed(); geo.computeVertexNormals(); g.add(new THREE.Mesh(geo, M(0x6b6d72, { side: THREE.DoubleSide, roughness: 0.95 })));
      let run = 40; if (!p.bare) for (let i = 1; i < Q.length; i++) { const [x, y, z] = Q[i], q = Q[i - 1]; run += Math.hypot(x - q[0], y - q[1]); const lo = heightAt(x, y); if (run < 80 || z - lo < 7) continue; run = 0; const c = new THREE.Mesh(new THREE.CylinderGeometry(1.6, 1.6, z - lo, 12), M(0x5d5f64)); c.position.set(x - p.x, (z + lo) / 2 - 1.5, -(y - p.y)); g.add(c); }
      return g; },
    arch: (p) => { // 橋を下から支える鉄のアーチ（ends = 両岸の付け根 [x, y, z]、top = アーチのてっぺん、deck = 路面の高さ、posts = 岸の側の脚 [x, y]）
      const g = new THREE.Group(), m = M(p.color || 0x4c6275, { roughness: 0.8 }), [a, b] = p.ends, n = 14, l = Math.hypot(b[0] - a[0], b[1] - a[1]), nx = -(b[1] - a[1]) / l, ny = (b[0] - a[0]) / l;
      const at = (k, s, d) => { const u = k / n, z = a[2] + (b[2] - a[2]) * u; return V(a[0] + (b[0] - a[0]) * u + nx * s, a[1] + (b[1] - a[1]) * u + ny * s, z + (p.top - z) * 4 * u * (1 - u) - d * (1.6 - 2.4 * u * (1 - u))); }, o = V(p.x, p.y, 0);
      const bar = (u, v, w) => { const d = v.clone().sub(u), L = d.length(), q = B(w, L, w, 0); q.material = m; q.position.copy(u).addScaledVector(d, 0.5).sub(o); q.quaternion.setFromUnitVectors(UP, d.divideScalar(L)); g.add(q); }, up = (v, z) => new THREE.Vector3(v.x, z, v.z);
      for (const s of [-3, 3]) for (let k = 0; k <= n; k++) {
        const c = at(k, s, 0), e = at(k, s, 5); bar(c, e, 0.4); if (p.deck - c.y > 1.5) bar(c, up(c, p.deck - 1), 0.6);
        if (k < n) { bar(c, at(k + 1, s, 0), 0.9); bar(e, at(k + 1, s, 5), 0.9); bar(k % 2 ? c : e, at(k + 1, s, k % 2 ? 5 : 0), 0.35); }
        if (s > 0) { bar(c, at(k, -s, 0), 0.4); bar(e, at(k, -s, 5), 0.4); }
      }
      for (const [x, y] of p.posts || []) for (const s of [-3, 3]) bar(V(x + nx * s, y + ny * s, heightAt(x, y) - 2), V(x + nx * s, y + ny * s, p.deck - 1), 0.8);
      return g; },
    wagon: (p) => { // 貨車（長さ約14m）。open = 屋根のない低い箱、loco = 機関車。屋根つきの箱は真ん中の扉が両側とも開いていて、中の人が見えるよう屋根を透かす
      const g = new THREE.Group(), c = p.color || 0x74402a, k = 0x25272b, L = 13.6, box = (w, h, d, x, y, z, q, o) => { const b = B(w, h, d, q, o); b.position.set(x, y, z); g.add(b); return b; };
      box(L, 0.4, 2.8, 0, 1, 0, k); for (const x of [-4.6, 4.6]) box(2.8, 0.8, 2.2, x, 0.45, 0, k);
      if (p.loco) { box(L - 1, 2.2, 2.2, 0.4, 2.3, 0, c); box(2.8, 3, 2.8, -4.6, 2.7, 0, c); box(2.9, 0.8, 2.5, -4.6, 3.3, 0, k); return g; }
      const h = p.open ? 1.3 : 2.9; for (const x of [-L / 2, L / 2]) box(0.15, h, 2.8, x, 1.2 + h / 2, 0, c);
      for (const z of [-1.35, 1.35]) if (p.open) box(L, h, 0.15, 0, 1.2 + h / 2, z, c); else for (const x of [-1, 1]) box((L - 3) / 2, h, 0.15, x * (L + 3) / 4, 1.2 + h / 2, z, c);
      if (!p.open) box(L, 0.12, 2.8, 0, 4.15, 0, c, { transparent: true, opacity: 0.35, depthWrite: false }); return g; },
    blast: (p) => { // 爆発（from の時刻に火の玉、そのあと to まで煙）
      const g = new THREE.Group(), S = Array.from({ length: 16 }, (_, i) => { const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: SMOKE, color: i < 6 ? 0xff7a1e : 0x3b3836, transparent: true, depthWrite: false })); g.add(s); return s; }), R = p.r || 8, rnd = (i, k) => (Math.sin(i * 12.9898 + k * 78.233) * 43758.5453 % 1 + 1) % 1 - 0.5;
      movers.push((t) => { const u = t - p.from; S.forEach((s, i) => {
        if (i < 6) { s.visible = u >= 0 && u < 2.6; s.position.set(rnd(i, 1) * R * 1.4, R * (0.3 + rnd(i, 2) + u * 0.35), rnd(i, 3) * R * 1.4); s.scale.setScalar(R * Math.min(1.6, 0.5 + u * 2)); s.material.opacity = clamp((2.6 - u) / 1.4, 0, 0.95); return; }
        const life = 9, w = ((u - (i - 6) * 0.9) % life + life) % life; s.visible = u > (i - 6) * 0.9 && u < p.to - p.from; s.position.set(rnd(i, 1) * R + w * 0.9, w * 2.1, rnd(i, 3) * R); s.scale.setScalar(R * (0.9 + w * 0.22)); s.material.opacity = 0.95 * clamp(w, 0, 1) * (1 - w / life) * clamp((p.to - t) / 8, 0, 1); }); });
      return g; },
    crate: (p) => { // 空から落とされた木箱（smoke = [出始め, 消える時刻] で、目印の赤い煙を上げる）
      const g = new THREE.Group(), box = (w, h, d, x, y, z, c) => { const b = B(w, h, d, c); b.position.set(x, y, z); g.add(b); };
      box(2.4, 1.4, 1.6, 0, 0.75, 0, 0x96683c); for (const x of [-1.1, 0, 1.1]) box(0.14, 1.5, 1.7, x, 0.76, 0, 0x64431f); for (const z of [-0.8, 0.8]) box(2.5, 0.16, 0.12, 0, 1.4, z, 0x64431f);
      if (p.smoke) {
        const [a, b] = p.smoke, S = Array.from({ length: 12 }, () => { const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: SMOKE, color: 0xb0282c, transparent: true, depthWrite: false })); g.add(s); return s; }), life = 7;
        movers.push((t) => S.forEach((s, i) => { const u = t - a - i * life / S.length, w = ((u % life) + life) % life; s.visible = u >= 0 && t < b; s.position.set(w * 0.35 + Math.sin(i * 2.4 + w) * 0.5, 1.6 + w * 2, Math.cos(i * 1.7 + w) * 0.5); s.scale.setScalar(1.6 + w * 0.75); s.material.opacity = 0.75 * clamp(w * 2, 0, 1) * (1 - w / life) * clamp((b - t) / 6, 0, 1); }));
      }
      return g; },
    ship: (p) => { // 停泊している貨物船。hull = 甲板のふちの点、deck = 甲板の高さ、bow = 船首の一段高い所 {x, z}、stacks = コンテナの山 {x, y, dy, z, n: [段の数, …]}（x は西の端。n は北から1列ずつ）、blocks = 箱 [x0, x1, y0, y1, z0, z1, 色, 透け]、ramps = 渡り板 [x, 岸の y, 岸の z, 船の y, 船の z, 幅]。長さはすべて地図の座標
      const g = new THREE.Group(), box = (x0, x1, y0, y1, z0, z1, c, o) => { const b = B(x1 - x0, z1 - z0, y1 - y0, c, o); b.position.set((x0 + x1) / 2 - p.x, (z0 + z1) / 2, -((y0 + y1) / 2 - p.y)); g.add(b); return b; };
      const slab = (pts, z0, z1, c) => { const m = new THREE.Mesh(new THREE.ExtrudeGeometry(new THREE.Shape(pts.map(([x, y]) => new THREE.Vector2(x - p.x, y - p.y))), { depth: z1 - z0, bevelEnabled: false }).rotateX(-Math.PI / 2), M(c)); m.position.y = z0; g.add(m); };
      slab(p.hull, -2, 2.2, 0x5a2622); slab(p.hull, 2.2, p.deck - 0.1, 0x2b3036); slab(p.hull, p.deck - 0.1, p.deck, 0x6d3f36);
      if (p.bow) slab([[p.bow.x, p.hull.reduce((a, q) => Math.max(a, q[0] <= p.bow.x + 6 ? q[1] : -1e9), -1e9)], ...p.hull.filter((q) => q[0] > p.bow.x + 6), [p.bow.x, p.hull.reduce((a, q) => Math.min(a, q[0] <= p.bow.x + 6 ? q[1] : 1e9), 1e9)]], p.deck, p.bow.z, 0x3a3f45);
      const C = [0x7d3a2b, 0x3c5a4a, 0x35506b, 0x8a5a33, 0x6b6f73, 0x5f2f2c]; let k = 0;
      for (const s of p.stacks || []) s.n.forEach((n, i) => { for (let j = 0; j < n; j++) box(s.x, s.x + 12.2, s.y - (i + 1) * s.dy + 0.08, s.y - i * s.dy - 0.08, s.z + j * 2.8, s.z + j * 2.8 + 2.74, C[(k += 1 + ((i * 7 + j * 5) % 3)) % C.length]); });
      for (const [x0, x1, y0, y1, z0, z1, c, o] of p.blocks || []) box(x0, x1, y0, y1, z0, z1, c, o ? { transparent: true, opacity: o, depthWrite: false } : undefined);
      for (const [x, ya, za, yb, zb, w] of p.ramps || []) { const l = Math.hypot(yb - ya, zb - za), b = B(w, 0.25, l, 0xb9b3a4); b.position.set(x - p.x, (za + zb) / 2, -((ya + yb) / 2 - p.y)); b.rotation.x = Math.atan2(zb - za, yb - ya); g.add(b); }
      return g; },
    rig: (p) => { // 海の上のやぐら（オイルリグ）。座標は p を原点にした [横, 奥, 高さ]（rot で回す）。boxes = [x0, x1, y0, y1, z0, z1, 色, 透け]、tubes = [端, 端, 半径, 色]、bars = [端, 端, 太さ, 色]、stairs = [下の端, 上の端, 幅]、rails = 足元の折れ線、towers = 四角い格子の塔。部品が多いので、色ごとに1つにまとめて描く
      const g = new THREE.Group(), S = new Map(), at = ([x, y, z]) => new THREE.Vector3(x, z, -y), Q0 = new THREE.Quaternion(), geo = { box: new THREE.BoxGeometry(1, 1, 1), tube: new THREE.CylinderGeometry(1, 1, 1, 16), lamp: new THREE.SphereGeometry(1, 8, 6) };
      const put = (k, c, o, pos, q, sx, sy, sz) => { const i = `${k}|${c}|${o || ''}`; if (!S.has(i)) S.set(i, []); S.get(i).push(new THREE.Matrix4().compose(pos, q, new THREE.Vector3(sx, sy, sz))); };
      const rod = (k, a, b, w, c) => { const d = b.clone().sub(a), l = d.length(); put(k, c, 0, a.clone().add(b).multiplyScalar(0.5), new THREE.Quaternion().setFromUnitVectors(UP, d.divideScalar(l)), w, l, w); }, Y = 0xd6a51f;
      const rail = (P) => P.slice(1).forEach((b, i) => { const a = P[i], n = Math.max(1, Math.round(Math.hypot(b[0] - a[0], b[1] - a[1]) / 2.4)); for (const h of [0.55, 1.05]) rod('box', at([a[0], a[1], a[2] + h]), at([b[0], b[1], b[2] + h]), 0.07, Y); for (let k = 0; k <= n; k++) { const q = [0, 1, 2].map((j) => a[j] + (b[j] - a[j]) * k / n); rod('box', at(q), at([q[0], q[1], q[2] + 1.05]), 0.07, Y); } });
      for (const [x0, x1, y0, y1, z0, z1, c, o] of p.boxes || []) put('box', c, o, at([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2]), Q0, x1 - x0, z1 - z0, y1 - y0);
      for (const q of p.tubes || []) rod('tube', at(q), at(q.slice(3)), q[6], q[7]);
      for (const q of p.bars || []) rod('box', at(q), at(q.slice(3)), q[6], q[7]);
      for (const [x0, y0, z0, x1, y1, z1, w] of p.stairs || []) {
        const n = Math.max(2, Math.round((z1 - z0) / 0.32)), l = Math.hypot(x1 - x0, y1 - y0), nx = -(y1 - y0) / l * w / 2, ny = (x1 - x0) / l * w / 2, q = new THREE.Quaternion().setFromAxisAngle(UP, Math.atan2(y1 - y0, x1 - x0) * -1);
        for (let k = 0; k < n; k++) { const u = (k + 0.5) / n; put('box', 0x55595c, 0, at([x0 + (x1 - x0) * u, y0 + (y1 - y0) * u, z0 + (z1 - z0) * (k + 1) / n - 0.05]), q, l / n * 1.05, 0.08, w); }
        for (const s of [-1, 1]) { const a = [x0 + nx * s, y0 + ny * s, z0], b = [x1 + nx * s, y1 + ny * s, z1]; rod('box', at(a), at(b), 0.2, Y); rail([a, b]); }
      }
      for (const P of p.rails || []) rail(P);
      for (const [x, y, z0, h0, z1, h1, c, n] of p.towers || []) for (let k = 0; k < n; k++) {
        const L = [k / n, (k + 1) / n].map((u) => [h0 + (h1 - h0) * u, z0 + (z1 - z0) * u]), C = L.map(([h, z]) => [[-h, -h], [h, -h], [h, h], [-h, h]].map(([a, b]) => at([x + a, y + b, z])));
        for (let i = 0; i < 4; i++) { const j = (i + 1) % 4; rod('box', C[0][i], C[1][i], 0.4, c); rod('box', C[1][i], C[1][j], 0.22, c); rod('box', C[0][i], C[1][j], 0.18, c); rod('box', C[0][j], C[1][i], 0.18, c); }
      }
      for (const q of p.lamps || []) put('lamp', q[3], 'lit', at(q), Q0, 0.35, 0.35, 0.35);
      for (const [i, L] of S) { const [k, c, o] = i.split('|'), lit = o === 'lit', m = new THREE.InstancedMesh(geo[k], lit ? new THREE.MeshBasicMaterial({ color: +c }) : M(+c, o ? { transparent: true, opacity: +o, depthWrite: false } : {}), L.length); L.forEach((q, j) => m.setMatrixAt(j, q)); g.add(m); }
      if (p.circle) { const [x, y, z, r, c] = p.circle, m = new THREE.Mesh(new THREE.RingGeometry(r - 0.5, r, 48).rotateX(-Math.PI / 2), M(c)); m.position.copy(at([x, y, z])); g.add(m); }
      return g; },
    tank: (p) => { // 円い貯蔵タンク（r = 半径、h = 地面から天板まで。まわりに歩ける足場と手すりが付く）
      const g = new THREE.Group(), add = (geo, c, y) => { const m = new THREE.Mesh(geo, M(c, { side: THREE.DoubleSide })); m.position.y = y; g.add(m); }, tube = (r, y, w) => add(new THREE.TorusGeometry(r, w, 6, 48).rotateX(Math.PI / 2), 0xc98f35, y);
      add(new THREE.CylinderGeometry(p.r, p.r, p.h, 48), p.color || 0x2f5a45, p.h / 2); add(new THREE.CylinderGeometry(p.r - 0.4, p.r - 0.4, 0.1, 48), 0xb39a78, p.h + 0.05); add(new THREE.RingGeometry(p.r, p.r + 1.6, 48).rotateX(-Math.PI / 2), 0x8c8474, p.h); tube(p.r + 1.6, p.h + 1, 0.07); tube(p.r + 1.6, p.h + 0.5, 0.05); return g; },
    lift: () => { const g = new THREE.Group(), a = B(5, 0.8, 2, 0xd9a21b), b = B(4, 0.5, 1.8, 0xd9a21b); a.position.y = 0.7; b.position.y = 3.2; g.add(a, b); for (const r of [-0.6, 0.6]) { const s = B(0.25, 3, 0.25, 0x333333); s.position.y = 2; s.rotation.z = r; g.add(s); } return g; },
  };
  for (const p of PROPS) {
    const z = p.z ?? underFloor(p.x, p.y, 16) ?? groundZ(p.x, p.y), g = make[p.kind](p);
    g.position.copy(V(p.x, p.y, p.kind === 'arch' ? 0 : z)); g.rotation.y = (p.rot || 0) * Math.PI / 180; if (p.s) g.scale.setScalar(p.s); (p.kind === 'crane' || p.kind === 'box' ? scene : parent).add(g);
    if (p.keys || p.from != null || p.to != null) movers.push((t) => {
      g.visible = t >= (p.from ?? -1e9) && t < (p.to ?? 1e9); if (!p.keys || !g.visible) return;
      const K = p.keys, n = K.length; let i = 0; while (i < n - 2 && K[i + 1][0] <= t) i++; const a = K[i], b = K[Math.min(i + 1, n - 1)], u = b[0] > a[0] ? clamp((t - a[0]) / (b[0] - a[0]), 0, 1) : 0, m = (j) => (a[j] || 0) + ((b[j] || 0) - (a[j] || 0)) * u;
      g.position.copy(V(m(1), m(2), m(3))); g.rotation.set(0, m(4) * Math.PI / 180, m(5) * Math.PI / 180, 'YZX');
    });
  }
}

// ---------------------------------------------------------------- tracks
// 1) キー（観測点）の間を「行き過ぎない」3次曲線（PCHIP）でつなぐ
// 2) 乗り物の種類に応じてならし、位置・速度が急に変わらない軌道を 0.2 秒刻みで前もって作る
// 3) 再生時はその表を読むだけ（コマ落ちと、再生速度による動きの違いを防ぐ）
const DT = 0.2, BT0 = SCENE.start - 1, BN = Math.ceil((SCENE.end + 3 - BT0) / DT) + 1;
const wrapPi = (a) => { while (a > Math.PI) a -= Math.PI * 2; while (a < -Math.PI) a += Math.PI * 2; return a; };
const segOf = (keys, t) => { let lo = 0, hi = keys.length - 1; while (lo < hi) { const m = (lo + hi + 1) >> 1; if (keys[m].t <= t) lo = m; else hi = m - 1; } return lo; };
// 前後の傾きから、行き過ぎない接線を決める（向きが変わる所・止まっている所は 0）
const tangent = (d0, h0, d1, h1) => (d0 * d1 <= 0 ? 0 : (3 * (h0 + h1)) / ((2 * h1 + h0) / d0 + (h1 + 2 * h0) / d1));
const cubic = (p1, p2, m1, m2, h, u) => { const u2 = u * u, u3 = u2 * u; return (2 * u3 - 3 * u2 + 1) * p1 + (u3 - 2 * u2 + u) * h * m1 + (3 * u2 - 2 * u3) * p2 + (u3 - u2) * h * m2; };
function pchip(keys, t, pos) {
  const n = keys.length, i = segOf(keys, t);
  if (t <= keys[0].t) return { p: pos(0), seg: 0 };
  if (i >= n - 1) return { p: pos(n - 1), seg: n - 1 };
  if (keys[i + 1].jump) return { p: pos(i), seg: i };
  const A = pos(i), B = pos(i + 1), h = keys[i + 1].t - keys[i].t, u = (t - keys[i].t) / h;
  const P = i > 0 && !keys[i].jump ? pos(i - 1) : null, Q = i + 2 < n && !keys[i + 2].jump ? pos(i + 2) : null;
  const h0 = P ? keys[i].t - keys[i - 1].t : 0, h1 = Q ? keys[i + 2].t - keys[i + 1].t : 0, out = [];
  for (let c = 0; c < 3; c++) {
    const d = (B[c] - A[c]) / h;
    out.push(cubic(A[c], B[c], P ? tangent((A[c] - P[c]) / h0, h0, d, h) : 0, Q ? tangent(d, h, (Q[c] - B[c]) / h1, h1) : 0, h, u));
  }
  return { p: out, seg: i };
}
// tight（地下の通路に沿わせた所）は平均の幅を狭めて、曲がり角で壁へはみ出さないようにする
// 時刻ごとに幅 sg(i) 秒のガウス平均。端や境目では幅を狭めて、着地点や墜落点をずらさない
function gauss(src, n, sg) {
  const out = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    const s = sg(i) / DT;
    if (s < 0.3) { out[i] = src[i]; continue; }
    const R = Math.min(Math.ceil(s * 3), i, n - 1 - i); let w = 0, v = 0;
    for (let q = -R; q <= R; q++) { const g = Math.exp(-0.5 * (q / s) * (q / s)); w += g; v += g * src[i + q]; }
    out[i] = v / w;
  }
  return out;
}
const sample = (arr, t) => { const f = clamp((t - BT0) / DT, 0, BN - 1.001), i = Math.floor(f), u = f - i; return arr[i] + (arr[i + 1] - arr[i]) * u; };

// ---- 客船：位置はキーをなめらかにつなぎ、向きは観測した船首方位（hdg、度・北=0・時計回り）をつなぐ
const yb = { x: new Float64Array(BN), y: new Float64Array(BN), h: new Float64Array(BN) };
if (YACHT) {
  const yk = YACHT.keys;
  const X = new Float64Array(BN), Y = new Float64Array(BN), H = new Float64Array(BN);
  const hk = yk.filter((k) => k.hdg != null); let acc = 0;
  hk.forEach((k, i) => { const m = (90 - k.hdg) * Math.PI / 180; k.hr = i ? hk[i - 1].hr + wrapPi(m - hk[i - 1].hr) : m; acc = i; });
  for (let i = 0; i < BN; i++) {
    const t = BT0 + i * DT, p = pchip(yk, t, (q) => [yk[q].x, yk[q].y, 0]).p; X[i] = p[0]; Y[i] = p[1];
    H[i] = pchip(hk, t, (q) => [hk[q].hr, 0, 0]).p[0];
  }
  yb.x = gauss(X, BN, () => 6); yb.y = gauss(Y, BN, () => 6); yb.h = gauss(H, BN, () => 6);
}
const yachtAt = (t) => ({ x: sample(yb.x, t), y: sample(yb.y, t), z: 0 });
const yachtHeading = (t) => sample(yb.h, t);

// ---- 人・乗り物
const SMOOTH = { heli: 1.4, boat: 1.2, pboat: 1.2, car: 1.0, bike: 0.8, diver: 1.0, foot: 0.5, ride: 0, lying: 0, wreck: 0, gap: 0 };
// キーの位置（時刻 t の客船の位置・向きに合わせて置く）。rel:'Y'=東西南北のずれ、'YL'=船の向き基準、それ以外は地図座標
function anchor(k, ship) {
  if (k.rel === 'YL') return [ship.x + k.fw * ship.c - k.lt * ship.s, ship.y + k.fw * ship.s + k.lt * ship.c, k.z0];
  if (k.rel === 'Y') return [ship.x + k.dx, ship.y + k.dy, k.z0];
  return [k.x, k.y, k.z0];
}
function bakeActor(a) {
  const X = new Float64Array(BN), Y = new Float64Array(BN), Z = new Float64Array(BN), seg = new Int16Array(BN);
  const ks = a.keys, edges = ks[0].carrier || !['heli', 'boat', 'car', 'bike'].includes(ks[0].mode) ? [ks[0].t] : [];
  ks.forEach((k, i) => { if (i && (k.jump || k.hard || k.carrier || ks[i - 1].carrier || (k.mode !== ks[i - 1].mode && ['wreck', 'gap'].includes(k.mode)))) edges.push(k.t); });
  const ship = { x: 0, y: 0, c: 1, s: 0 };
  for (let i = 0; i < BN; i++) {
    const t = BT0 + i * DT, h = yb.h[i]; ship.x = yb.x[i]; ship.y = yb.y[i]; ship.c = Math.cos(h); ship.s = Math.sin(h);
    const r = pchip(ks, t, (q) => anchor(ks[q], ship)), k = ks[r.seg]; seg[i] = r.seg;
    if (k.carrier?.bk && t >= k.t) { X[i] = k.carrier.bk.x[i]; Y[i] = k.carrier.bk.y[i]; Z[i] = k.carrier.bk.z[i]; } else { X[i] = r.p[0]; Y[i] = r.p[1]; Z[i] = r.p[2]; }
  }
  // 最初のキーより前は点対称に延長しておく（動き出しで急に加速して見えないように）
  const i0 = clamp(Math.ceil((ks[0].t - BT0) / DT), 0, BN - 1); if (!ks[0].carrier && ['heli', 'boat', 'car', 'bike'].includes(ks[0].mode)) for (const A of [X, Y, Z]) for (let i = 1; i <= Math.min(i0, 40); i++) A[i0 - i] = 2 * A[i0] - A[i0 + i];
  const sg = new Float64Array(BN);
  for (let i = 0; i < BN; i++) { const t = BT0 + i * DT; let d = 1e9; for (const e of edges) d = Math.min(d, Math.abs(t - e)); const k = ks[seg[i]]; sg[i] = Math.min((SMOOTH[k.mode] || 0) * (k.tight ? 0.35 : 1), Math.max(0, d - DT) / 3); }
  const f = (i) => sg[i];
  const x = gauss(X, BN, f), y = gauss(Y, BN, f), z = gauss(Z, BN, f);
  // 向き：進行方向。計器の方位があればそれを優先。傾き：旋回の速さと速度から（つり合い旋回）
  const yawRaw = new Float64Array(BN), sp = new Float64Array(BN); let last = null;
  for (let i = 0; i < BN; i++) {
    const p = Math.max(0, i - 2), q = Math.min(BN - 1, i + 2), dx = (x[q] - x[p]) / ((q - p) * DT), dy = (y[q] - y[p]) / ((q - p) * DT);
    sp[i] = seg[p] !== seg[q] && ks[seg[q]].jump ? 0 : Math.hypot(dx, dy);
    const onShip = YACHT && ['foot', 'lying'].includes(ks[seg[i]].mode) && Math.hypot(x[i] - yb.x[i], y[i] - yb.y[i]) < 70 && z[i] > 2;
    let w = onShip ? yb.h[i] : sp[i] > 1.5 ? Math.atan2(dy, dx) : last;
    if (w == null) w = 0;
    last = last == null ? w : last + wrapPi(w - last); yawRaw[i] = last;
  }
  const yaw = gauss(yawRaw, BN, (i) => (ks[seg[i]].mode === 'heli' ? 1.2 : 0.6)), bank = new Float64Array(BN);
  for (let i = 1; i < BN - 1; i++) bank[i] = Math.atan(clamp(sp[i] * (yaw[i + 1] - yaw[i - 1]) / (2 * DT) / 9.8, -0.9, 0.9));
  a.bk = { x, y, z, seg, yaw, sp: gauss(sp, BN, () => 1), bank: gauss(bank, BN, () => 0.8) };
}
// 地形ができてから呼ぶ。with:'id'（同乗）は乗り物側の軌道をそのまま使うので、乗り物側を先に作る
function resolveTracks() {
  const byId = new Map(ACTORS.map((a) => [a.id, a]));
  for (const a of ACTORS) {
    a.keys.sort((p, q) => p.t - q.t);
    for (const k of a.keys) {
      if (k.with) { k.carrier = byId.get(k.with); continue; }
      const i = clamp(Math.round((k.t - BT0) / DT), 0, BN - 1), h = yb.h[i], ship = { x: yb.x[i], y: yb.y[i], c: Math.cos(h), s: Math.sin(h) };
      k.z0 = 0; const p = anchor(k, ship);
      k.z0 = k.z == null ? groundZ(p[0], p[1]) + (k.mode === 'heli' || k.mode === 'wreck' ? 2.6 : 0) : k.z;
    }
  }
  const done = new Set(), again = new Set(); // again = 別の時刻に、お互いを乗せ合う2人。片方を仮に作っておき、相手ができてから作り直す
  const place = (a) => { a.keys.forEach((k, n) => { if (!k.carrier) return; const i = clamp(Math.round((k.t - BT0) / DT), 0, BN - 1), b = k.carrier.bk, q = a.keys[n - 1]; [k.x, k.y, k.z0] = b ? [b.x[i], b.y[i], b.z[i]] : q ? [q.x, q.y, q.z0] : [0, 0, 0]; }); bakeActor(a); };
  const bake = (a) => {
    if (done.has(a)) return; done.add(a);
    for (const k of a.keys) if (k.carrier) { bake(k.carrier); if (!k.carrier.bk) again.add(a); }
    place(a);
  };
  ACTORS.forEach(bake); again.forEach(place);
}
function actorAt(a, t) {
  const ks = a.keys;
  if (t < ks[0].t - 0.01) return null;
  const b = a.bk, seg = t <= ks[0].t ? 0 : segOf(ks, t), k = ks[seg];
  // 瞬間移動（病院への搬送など）の境目では、前後の位置を混ぜない
  const f = clamp((t - BT0) / DT, 0, BN - 1.001); let i = Math.floor(f), u = f - i;
  if (b.seg[i] !== b.seg[i + 1] && ks[b.seg[i + 1]].jump) { u = seg === b.seg[i] ? 0 : 1; }
  const L = (arr) => arr[i] + (arr[i + 1] - arr[i]) * u;
  let st = a.states[0];
  for (const s of a.states) if (s.t <= t) st = s;
  let hud = null, best = 9;
  a.hudKeys ||= ks.filter((kk) => kk.hud);
  { for (const kk of a.hudKeys) { if (Math.abs(kk.t - t) < best) { best = Math.abs(kk.t - t); hud = { ...kk.hud, at: kk.t }; } } }
  return { x: L(b.x), y: L(b.y), z: L(b.z), yaw: L(b.yaw), sp: L(b.sp), bank: L(b.bank), mode: k.mode, conf: k.conf, note: k.note, state: st.state, stNote: st.note, hud, seg };
}

// 前の点 p から q までに、瞬間移動か「位置不明」をはさむか（軌跡の線を、そこで切る）
const broken = (a, p, q) => { if (p.mode === 'gap' || q.mode === 'gap' || Math.hypot(q.x - p.x, q.y - p.y) > 55) return true; for (let s = p.seg + 1; s <= q.seg; s++) if (a.keys[s].jump) return true; return false; };

// ---------------------------------------------------------------- models
function heliModel(color, police) {
  const g = new THREE.Group();
  const bodyM = M(police ? 0x1d2433 : color, { metalness: 0.35, roughness: 0.35 });
  const body = new THREE.Mesh(new THREE.SphereGeometry(1, 18, 12), bodyM); body.scale.set(4.4, 2.3, 2.2); g.add(body);
  if (police) { const band = new THREE.Mesh(new THREE.SphereGeometry(1.02, 18, 12, 0, Math.PI * 2, Math.PI * 0.42, Math.PI * 0.2), M(0xf4f4f4)); band.scale.copy(body.scale); g.add(band); }
  else { const st = new THREE.Mesh(new THREE.SphereGeometry(1.02, 18, 12, 0, Math.PI * 2, Math.PI * 0.45, Math.PI * 0.1), M(0xffffff)); st.scale.copy(body.scale); g.add(st); }
  const glass = new THREE.Mesh(new THREE.SphereGeometry(1, 14, 10), M(0x10161f, { metalness: 0.8, roughness: 0.1 })); glass.scale.set(2, 1.5, 1.7); glass.position.set(2.8, 0.5, 0); g.add(glass);
  const boom = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.75, 7.5, 8), bodyM); boom.rotation.z = Math.PI / 2; boom.position.set(-6.8, 0.4, 0); g.add(boom);
  const fin = new THREE.Mesh(new THREE.BoxGeometry(1.8, 2.8, 0.3), bodyM); fin.position.set(-10.3, 1.5, 0); g.add(fin);
  const skM = M(0x222222);
  for (const s of [-1, 1]) { const sk = new THREE.Mesh(new THREE.BoxGeometry(6.4, 0.22, 0.22), skM); sk.position.set(0.3, -2.6, s * 1.4); g.add(sk); }
  const rotor = new THREE.Group(); rotor.position.set(0, 2.45, 0);
  for (let k = 0; k < 2; k++) { const b = new THREE.Mesh(new THREE.BoxGeometry(14, 0.12, 0.55), M(0x1a1a1a)); b.rotation.y = k * Math.PI / 2; rotor.add(b); }
  const disc = new THREE.Mesh(new THREE.CircleGeometry(7, 32).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.08, depthWrite: false }));
  rotor.add(disc); g.add(rotor);
  const tr = new THREE.Mesh(new THREE.BoxGeometry(0.12, 2.6, 0.32), M(0x1a1a1a)); tr.position.set(-10.3, 1.4, 0.45); g.add(tr);
  g.userData = { rotor, tr, paint: [bodyM] };
  return g;
}
function personModel(color) {
  const g = new THREE.Group();
  const b = new THREE.Mesh(new THREE.CapsuleGeometry(0.42, 1.0, 4, 10), M(color)); b.position.y = 0.95; g.add(b); g.userData.paint = [b.material];
  const h = new THREE.Mesh(new THREE.SphereGeometry(0.3, 12, 10), M(0xf1d3bd)); h.position.y = 1.98; g.add(h);
  return g;
}
function lyingModel(color) {
  const g = personModel(color); g.rotation.z = Math.PI / 2; g.position.y = 0.45;
  const w = new THREE.Group(); w.add(g); w.userData.paint = g.userData.paint; return w;
}
function diverModel(color) {
  const g = lyingModel(color);
  const tank = new THREE.Mesh(new THREE.CylinderGeometry(0.25, 0.25, 0.9), M(0xffc400)); tank.rotation.z = Math.PI / 2; tank.position.set(0, 0.85, 0); g.add(tank);
  return g;
}
function boatModel(police) {
  const g = new THREE.Group();
  const hull = new THREE.Mesh(new THREE.BoxGeometry(9, 1.6, 3), M(police ? 0xf2f2f2 : 0x333333)); hull.position.y = 0.4; g.add(hull);
  const bow = new THREE.Mesh(new THREE.ConeGeometry(1.5, 3, 4), M(police ? 0xf2f2f2 : 0x333333)); bow.rotation.z = -Math.PI / 2; bow.rotation.x = Math.PI / 4; bow.position.set(5.6, 0.4, 0); g.add(bow);
  const stripe = new THREE.Mesh(new THREE.BoxGeometry(9.05, 0.4, 3.05), M(0x2f6bff)); stripe.position.y = 0.6; g.add(stripe); g.userData.paint = [stripe.material];
  const cab = new THREE.Mesh(new THREE.BoxGeometry(3, 1.5, 2.4), M(0x1b2433)); cab.position.set(-0.5, 1.9, 0); g.add(cab);
  return g;
}
function carModel(police, color) {
  const g = new THREE.Group();
  if (!police) {
    const m = M(color || 0xa3161c, { metalness: 0.45, roughness: 0.35 });
    const b = new THREE.Mesh(new THREE.BoxGeometry(4.7, 0.85, 2), m); b.position.y = 0.75; g.add(b); g.userData.paint = [m];
    const c = new THREE.Mesh(new THREE.BoxGeometry(2.3, 0.7, 1.75), M(0x0d1117, { metalness: 0.7, roughness: 0.1 })); c.position.set(-0.25, 1.5, 0); g.add(c);
    const r = new THREE.Mesh(new THREE.BoxGeometry(1.7, 0.08, 1.6), m); r.position.set(-0.3, 1.88, 0); g.add(r);
    for (const x of [-1.5, 1.5]) for (const z of [-0.95, 0.95]) { const w = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.42, 0.25, 14).rotateX(Math.PI / 2), M(0x111111)); w.position.set(x, 0.42, z); g.add(w); }
    const l = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.2, 1.7), new THREE.MeshBasicMaterial({ color: 0xfff1c4 })); l.position.set(2.36, 0.85, 0); g.add(l);
    return g;
  }
  const b = new THREE.Mesh(new THREE.BoxGeometry(4.8, 1.05, 2), M(police ? 0x111111 : 0x777777, { metalness: 0.5, roughness: 0.3 })); b.position.y = 0.7; g.add(b); g.userData.paint = [b.material];
  const d = new THREE.Mesh(new THREE.BoxGeometry(2.2, 1.07, 2.02), M(0xf4f4f4)); d.position.set(0.1, 0.7, 0); g.add(d);
  const c = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.8, 1.8), M(0x0d1117, { metalness: 0.7, roughness: 0.1 })); c.position.set(-0.3, 1.55, 0); g.add(c);
  const bar = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.2, 1.4), new THREE.MeshBasicMaterial({ color: 0xff2040 })); bar.position.set(-0.3, 2.05, 0); g.add(bar);
  return g;
}
function bikeModel(color) {
  const g = new THREE.Group(), k = M(0x161616), m = M(0xc01f27, { metalness: 0.4, roughness: 0.35 });
  for (const x of [-0.75, 0.75]) { const w = new THREE.Mesh(new THREE.TorusGeometry(0.34, 0.1, 8, 18), k); w.position.set(x, 0.42, 0); g.add(w); }
  const b = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.35, 0.3), m); b.position.y = 0.75; g.add(b);
  const p = new THREE.Mesh(new THREE.CapsuleGeometry(0.3, 0.6, 4, 10), M(color)); p.position.set(-0.1, 1.35, 0); p.rotation.z = -0.35; g.add(p); g.userData.paint = [m, p.material];
  const h = new THREE.Mesh(new THREE.SphereGeometry(0.25, 12, 10), M(0xf1d3bd)); h.position.set(0.15, 2.0, 0); g.add(h);
  return g;
}
function smokeTex() {
  const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d');
  const gr = g.createRadialGradient(32, 32, 2, 32, 32, 32); gr.addColorStop(0, 'rgba(255,255,255,.9)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = gr; g.fillRect(0, 0, 64, 64); const t = new THREE.CanvasTexture(c); return t;
}
const SMOKE = smokeTex();

function buildYacht() {
  // 上空・横・後ろから写った配信の画面に合わせて組んだ客船（船首 +x、原点＝船の中心・海面）。
  // 船尾から順に：船尾デッキ → ジャグジー → ソファのデッキ → H（ヘリパッド）→ 上部構造 → 前甲板 → 船首
  const g = new THREE.Group();
  const L = YACHT.length, half = L / 2, B = 9;
  const shellMats = [];
  const SM = (c, o = {}) => { const m = M(c, o); shellMats.push(m); return m; };
  const box = (l, h, w, x, y, z, mat, parent = g) => { const m = new THREE.Mesh(new THREE.BoxGeometry(l, h, w), mat); m.position.set(x, y, z); parent.add(m); return m; };
  const plan = (x0, x1, w, r0, r1) => { // 前後の角を丸めた床の形
    const q = new THREE.Shape(); q.moveTo(x0 + r0, -w); q.lineTo(x1 - r1, -w); q.quadraticCurveTo(x1, -w, x1, 0); q.quadraticCurveTo(x1, w, x1 - r1, w); q.lineTo(x0 + r0, w); q.quadraticCurveTo(x0, w, x0, 0); q.quadraticCurveTo(x0, -w, x0 + r0, -w); return q;
  };
  const slab = (q, h, y, mat, parent = g) => { const e = new THREE.ExtrudeGeometry(q, { depth: h, bevelEnabled: false, curveSegments: 14 }); e.rotateX(-Math.PI / 2); const m = new THREE.Mesh(e, mat); m.position.y = y; parent.add(m); return m; };
  const white = SM(0xf7f7f4, { roughness: 0.4 }), teak = M(0xa8714a, { roughness: 0.85 }), green = M(0x1f7a72);
  const glassM = SM(0x0e1622, { metalness: 0.8, roughness: 0.15, emissive: 0x000000 });
  g.userData.glass = glassM;
  // 船体（下は紺、上は白）。船尾は低い
  const hull = (x0, y0, y1, mat, k = 1) => {
    const q = new THREE.Shape(); q.moveTo(x0, -B * k); q.lineTo(half - 34, -B * k); q.quadraticCurveTo(half - 8, -B * 0.75 * k, half, 0); q.quadraticCurveTo(half - 8, B * 0.75 * k, half - 34, B * k); q.lineTo(x0, B * k); q.quadraticCurveTo(x0 - 1.5, 0, x0, -B * k);
    return slab(q, y1 - y0, y0, mat);
  };
  hull(-half, -3.5, 1.6, SM(0x16223a), 1.004); hull(-half, 1.6, 4.0, white); hull(-half + 9, 4.0, 8.3, white); hull(20, 8.3, 9.3, white);
  // 船尾デッキ（星条旗・手すり）と海面の足場
  slab(plan(-half + 0.4, -half + 14, B - 0.4, 3, 0.1), 0.2, 4.0, teak); box(2.4, 0.3, 9, -half - 1.6, 0.9, 0, teak);
  const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.1, 4.4), white); pole.position.set(-half + 1, 6.4, 0); g.add(pole); box(1.9, 1.2, 0.05, -half - 0.1, 7.9, 0, M(0xb22234));
  // 丸窓のある白い壁（船尾の部屋）と、左右の階段
  slab(plan(-half + 5.5, -half + 14, 5.6, 5, 0.1), 4.2, 4.2, white);
  for (const zz of [-7, 7]) for (let q = 0; q < 6; q++) box(1.1, 0.25, 2.2, -half + 6.2 + q * 1.05, 4.9 + q * 0.7, zz, teak);
  // ジャグジーとソファのデッキ
  slab(plan(-half + 5, -half + 32, B - 0.5, 5, 0.1), 0.2, 8.3, teak);
  const rim = new THREE.Mesh(new THREE.CylinderGeometry(4.2, 4.2, 1.1, 28), white); rim.position.set(-52, 9.0, 0); g.add(rim);
  const jac = new THREE.Mesh(new THREE.CylinderGeometry(3.2, 3.2, 0.1, 28), M(0x3ec6e0, { emissive: 0x0a3340 })); jac.position.set(-52, 9.6, 0); g.add(jac);
  for (const [x, zz] of [[-44, -5], [-42, 4.5], [-46, 5]]) box(1.6, 0.7, 1.6, x, 8.9, zz, M(0x2d6b4a));
  // H のデッキ（1段上。後ろの縁は丸い）と、その下の部屋
  slab(plan(-38, -14, B - 1.4, 6, 0.1), 3.4, 8.4, white); slab(plan(-38.6, -14, B - 0.9, 6, 0.1), 0.25, 11.8, teak);
  const hc = document.createElement('canvas'); hc.width = hc.height = 128; const hg = hc.getContext('2d');
  hg.fillStyle = '#5d7fa8'; hg.beginPath(); hg.arc(64, 64, 62, 0, 7); hg.fill(); hg.strokeStyle = '#fff'; hg.lineWidth = 6; hg.beginPath(); hg.arc(64, 64, 55, 0, 7); hg.stroke();
  hg.fillStyle = '#fff'; hg.font = 'bold 76px sans-serif'; hg.textAlign = 'center'; hg.textBaseline = 'middle'; hg.fillText('H', 64, 68);
  const ht = new THREE.CanvasTexture(hc); ht.colorSpace = THREE.SRGBColorSpace;
  const pad = new THREE.Mesh(new THREE.CircleGeometry(5.2, 32).rotateX(-Math.PI / 2), new THREE.MeshStandardMaterial({ map: ht, roughness: 0.6 }));
  pad.rotation.y = Math.PI / 2; pad.position.set(-31, 12.12, 0); g.add(pad);
  for (const zz of [-5, 5]) box(7, 0.12, 5.5, -19, 15.2, zz, white); // 日よけ（バーラウンジ）
  // 上部構造：1段目（船室・廊下）→ 2段目（ラウンジ・操舵室）→ 屋根
  slab(plan(-14, 32, B - 1.3, 0.1, 9), 3.5, 8.3, white); slab(plan(-14.2, 32.2, B - 1.2, 0.1, 9), 1.3, 9.6, glassM);
  slab(plan(-16, 23, B - 1.8, 0.1, 9), 3.4, 11.9, white); slab(plan(-15.8, 23.3, B - 1.7, 0.1, 9), 1.3, 13.1, glassM);
  slab(plan(-22, 21, B - 1.6, 1, 9), 0.4, 15.4, white); slab(plan(-6, 14, 4.6, 1, 5), 1.6, 15.8, white);
  for (const zz of [-8.4, 8.4]) box(52, 0.12, 1.1, 1, 8.42, zz, teak); // 舷側の通路
  for (const [x, zz] of [[-13, -2], [-10.5, -2], [-13, 2], [-10.5, 2]]) { const d = new THREE.Mesh(new THREE.CapsuleGeometry(1.05, 1.6, 4, 12), white); d.position.set(x, 17.6, zz); g.add(d); }
  box(4.5, 0.4, 3.2, -1, 17.5, 0, glassM);
  const mast = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.7, 12), white); mast.position.set(6, 22.5, 0); g.add(mast); box(0.6, 0.3, 5, 6, 24.5, 0, white); box(0.6, 0.3, 3.4, 6, 26.6, 0, white);
  // 前甲板（青緑のソファと低い机）と船首
  const fd = new THREE.Shape(); fd.moveTo(25, -B + 0.7); fd.quadraticCurveTo(half - 9, -B * 0.7, half - 1.2, 0); fd.quadraticCurveTo(half - 9, B * 0.7, 25, B - 0.7); slab(fd, 0.15, 9.3, teak);
  box(3, 0.6, 3, 37, 9.8, 0, white); for (const zz of [-3.2, 3.2]) box(4.5, 0.7, 1.2, 44, 9.8, zz, green); box(1.2, 0.7, 5, 47, 9.8, 0, green);
  // 船内（透かしたときだけ見える）：床と部屋の枠
  const interior = new THREE.Group(); interior.visible = false; g.add(interior);
  const floorM = new THREE.MeshBasicMaterial({ color: 0x6c5137, transparent: true, opacity: 0.85 });
  const lineM = new THREE.LineBasicMaterial({ color: 0xffd3b0, transparent: true, opacity: 0.9 });
  const room = (l, w, h, x, y, z) => {
    const e = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(l, h, w)), lineM); e.position.set(x, y + h / 2, z); interior.add(e);
  };
  box(56, 0.15, 14, -6, 4.4, 0, floorM, interior);      // 下のデッキ
  room(12, 11, 3.6, -48, 4.3, 0);                       // 船尾の部屋
  room(22, 14, 3.2, -25, 8.5, 0);                       // サロン
  room(12, 6, 3.0, -4, 8.5, 4.4); room(12, 6, 3.0, -4, 8.5, -4.4); // 客室（右舷の通路から入る）
  room(16, 14, 3.0, 10, 8.5, 0); room(10, 12, 3.0, 27, 8.5, 0);      // 丸窓の広間・前方の広間
  room(14, 9, 3.6, -7, 4.3, 0);                                      // 金庫室
  room(26, 12, 3.0, -2, 12.0, 0); room(11, 12, 3.0, 17, 12.0, 0); // ラウンジ・操舵室
  const lift = new THREE.Mesh(new THREE.CylinderGeometry(1.2, 1.2, 11, 12, 1, true), new THREE.MeshBasicMaterial({ color: 0x9cc2ff, transparent: true, opacity: 0.35, side: THREE.DoubleSide })); lift.position.set(-13, 10, 0); interior.add(lift); // エレベーター
  for (const zl of DECK_LABELS) {
    const el = document.createElement('div'); el.className = 'zone'; el.textContent = zl.name;
    const o = new CSS2DObject(el); o.position.set(zl.fw, zl.z + 2.2, -zl.lt * 0.4); interior.add(o);
  }
  g.userData.shellMats = shellMats; g.userData.interior = interior;
  scene.add(g);
  const el = document.createElement('div'); el.className = 'plc'; el.innerHTML = placeHtml(`${YACHT.name}（${YACHT.sub}）`);
  const lo = new CSS2DObject(el); lo.position.set(0, 36, 0); g.add(lo); places.push({ el, o: lo, id: 'yacht' });
  return g;
}
// 「船内を透かす」：外壁を半透明にして、床・部屋の枠・場所の名札を出す
function applyCut() {
  if (!yachtObj) return;
  for (const m of yachtObj.userData.shellMats) { m.transparent = state.cut; m.opacity = state.cut ? 0.16 : 1; m.depthWrite = !state.cut; m.needsUpdate = true; }
  yachtObj.userData.interior.visible = state.cut;
}

// ---------------------------------------------------------------- actor objects
const actorObjs = new Map();
const plabels = document.createElement('div'); plabels.id = 'plabels';
const lines = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
$('labels').append(lines, plabels);
const labelSize = new ResizeObserver((es) => { for (const e of es) { const b = e.borderBoxSize[0]; e.target.lb.w = b.inlineSize; e.target.lb.h = b.blockSize; } });
function makeLabel(a) {
  const el = document.createElement('div'); el.className = 'lbl'; el.dataset.id = a.id; el.style.setProperty('--c', a.css); el.style.setProperty('--tc', teamColor(a));
  el.innerHTML = `<i></i><span class="n">${esc(a.name)}</span><span class="s"></span><span class="a"></span>`;
  const line = document.createElementNS('http://www.w3.org/2000/svg', 'line'); line.style.stroke = a.css; lines.appendChild(line);
  el.lb = { el, line, w: 70, h: 18, slot: null, ox: 0, oy: 0, on: false, sEl: el.children[2], aEl: el.children[3], st: '', al: '' };
  el.style.display = line.style.display = 'none';
  plabels.appendChild(el); labelSize.observe(el);
  return el;
}
function buildActors() {
  for (const a of ACTORS) {
    const police = a.team === 'police';
    const root = new THREE.Group(); scene.add(root);
    const body = new THREE.Group(); root.add(body);
    const models = { heli: heliModel(new THREE.Color(a.color).getHex(), police), foot: personModel(a.color), lying: lyingModel(a.color), diver: diverModel(a.color), boat: boatModel(police), pboat: boatModel(true), car: carModel(police, a.carColor), bike: bikeModel(a.color) };
    models.wreck = heliModel(0x2a2a2a, false);
    models.wreck.traverse((o) => { if (o.material && o.material.isMeshStandardMaterial) { o.material = o.material.clone(); o.material.emissive.set(0x3a0c00); } });
    for (const k in models) { models[k].visible = false; body.add(models[k]); }
    const paint = Object.keys(models).filter((k) => k !== 'wreck').flatMap((k) => models[k].userData.paint || []).map((m) => [m, m.color.getHex()]);
    const fire = [];
    for (let q = 0; q < 10; q++) {
      const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: SMOKE, color: q < 3 ? 0xff8a2a : 0x444444, transparent: true, depthWrite: false }));
      sp.visible = false; root.add(sp); fire.push(sp);
    }
    const lb = makeLabel(a).lb;
    const stemGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]);
    const stem = new THREE.Line(stemGeo, new THREE.LineBasicMaterial({ color: a.color, transparent: true, opacity: 0.75 })); scene.add(stem);
    const ring = new THREE.Mesh(new THREE.RingGeometry(2.6, 3.6, 32).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: a.color, transparent: true, opacity: 0.85, depthWrite: false })); scene.add(ring);
    const NTR = 180, tg = new THREE.BufferGeometry();
    tg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(NTR * 3), 3));
    tg.setAttribute('color', new THREE.BufferAttribute(new Float32Array(NTR * 3), 3));
    const trail = new THREE.Line(tg, new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.95 })); trail.frustumCulled = false; scene.add(trail);
    actorObjs.set(a.id, { a, paint, root, body, models, lb, stem, ring, trail, NTR, fire, trailN: 0, lastT: null, info: null, top: 0 });
  }
}

// 色分け：人ごとの色（data.js の color）か、陣営の色（TEAMS）か。陣営の色のときは、乗り物も塗る
const teamColor = (a) => (TEAMS.find((t) => t[0] === a.team) || [])[3] || '#888';
const colorOf = (a) => (state.duo ? teamColor(a) : a.color);
const byId = new Map(ACTORS.map((a) => [a.id, a])), sideOf = (id) => TEAMS.find((t) => t[0] === id) || ['', '', '', '#888'];
const sidesHtml = (e) => e.sides.map((id) => `<b class="side" style="--tc:${sideOf(id)[3]}">${esc(sideOf(id)[1])}</b>`).join('');
// 倒した人 → 倒れた人。同じ人が続けて倒したものは1行にまとめる。2人以上の候補は「か」でつなぐ
function killsHtml(e, tag = 'span') {
  const G = new Map(); for (const k of e.kills) { const id = [k.by, k.how, k.sure].join(); if (!G.has(id)) G.set(id, { ...k, ids: [] }); G.get(id).ids.push(k.id); }
  const who = (id) => `<${tag}${tag === 'button' ? ` type="button" data-who="${id}" title="${esc(byId.get(id).name)}さんを追う"` : ''} class="who1"><i style="background:${teamColor(byId.get(id))}"></i>${esc(byId.get(id).name)}</${tag}>`;
  return [...G.values()].map((k) => `<div class="ek">${k.sure ? '' : 'たぶん '}${k.by.map(who).join(' か ')}${k.how === '銃' ? '' : `（${esc(k.how)}）`} <span class="to">→</span> ${k.ids.map(who).join(' ')}</div>`).join('');
}
function paintColors() {
  $('legend').hidden = !state.duo; // 人ごとの色のときは、陣営の色の説明を出さない
  ACTORS.forEach((a, i) => {
    const o = actorObjs.get(a.id), c = colorOf(a); document.documentElement.style.setProperty(`--c${i}`, c);
    for (const [m, own] of o.paint) m.color.set(state.duo ? c : own);
    o.stem.material.color.set(c); o.ring.material.color.set(c); o.lastT = null; // 軌跡は次のコマで塗り直す
  });
}

// ---------------------------------------------------------------- event pulses
const pulses = [], shotsAt = [];
const rod = new THREE.CylinderGeometry(1, 1, 1, 6, 1, true), rodCut = new THREE.CylinderGeometry(1, 1, 1, 6, 25, true), UP = new THREE.Vector3(0, 1, 0);
{ const ix = rodCut.index.array, y = rodCut.attributes.position, keep = []; for (let i = 0; i < ix.length; i += 3) if (Math.floor((Math.min(y.getY(ix[i]), y.getY(ix[i + 1]), y.getY(ix[i + 2])) + 0.5) * 25 + 0.01) % 2 === 0) keep.push(ix[i], ix[i + 1], ix[i + 2]); rodCut.setIndex(keep); }
function buildPulses() {
  for (const e of EVENTS) {
    if (!['down', 'attack'].includes(e.type)) continue;
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.85, 1, 48).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: e.sides.length === 1 ? sideOf(e.sides[0])[3] : '#fff', transparent: true, depthWrite: false, side: THREE.DoubleSide }));
    ring.visible = false; scene.add(ring);
    let flash = null;
    if (e.type === 'attack') { flash = new THREE.Mesh(new THREE.SphereGeometry(1, 20, 14), new THREE.MeshBasicMaterial({ color: 0xffb347, transparent: true, depthWrite: false })); flash.visible = false; scene.add(flash); }
    pulses.push({ e, ring, flash });
    for (const k of e.kills) if (k.by.length === 1) { // 倒した人から倒れた人への線。推定なら、途切れた線
      const line = new THREE.Mesh(k.sure ? rod : rodCut, new THREE.MeshBasicMaterial({ color: teamColor(byId.get(k.by[0])), transparent: true, depthTest: false }));
      line.visible = false; line.renderOrder = 20; scene.add(line); shotsAt.push({ k, line }); // 透かした建物（7）より後に描く
    }
  }
}
const focusOf = (e) => e.fell.at(-1) || e.actors?.at(-1); // その出来事の中心の人。だれかが倒れたなら、倒れた人
function eventPos(e) {
  if (e.actors && e.actors.length) {
    const o = actorObjs.get(focusOf(e));
    const p = o && actorAt(o.a, e.t);
    if (p) return p;
  }
  if (e.at) return { x: e.at[0], y: e.at[1], z: e.at[2] || groundZ(e.at[0], e.at[1]) };
  const y = YACHT ? yachtAt(e.t) : O; return { x: y.x, y: y.y, z: 12 };
}

// ---------------------------------------------------------------- update per frame
let yachtObj;
const tmpC = new THREE.Color();
function update(t, now) {
  if (yachtObj) {
    const yp = yachtAt(t);
    yachtObj.position.copy(V(yp.x, yp.y, 0.2 + Math.sin(now / 900) * 0.15));
    yachtObj.rotation.y = yachtHeading(t);
  }
  if (ferris) ferris.rotateZ(0.0006);
  for (const f of movers) f(t);
  const camPos = camera.position;
  for (const o of actorObjs.values()) {
    const a = o.a, p = actorAt(a, t);
    o.info = p;
    const vis = !!p && p.mode !== 'gap' && !(p.z > cam.lid && Math.hypot(p.x - HOLE.x, p.y - HOLE.y) < HOLE.r); // 視点おまかせで消した階にいる人は、手前に大きくかぶるので出さない
    o.root.visible = vis; o.stem.visible = vis && state.stem; o.ring.visible = vis && state.stem; o.trail.visible = vis && state.trail;
    if (!vis) continue;
    const pos = V(p.x, p.y, p.z);
    o.root.position.copy(pos);
    o.body.rotation.set(0, p.yaw, 0);
    const look = p.mode === 'foot' && p.state === 'down' ? 'lying' : p.mode; for (const k in o.models) o.models[k].visible = k === look;
    const heli = o.models.heli;
    if (p.mode === 'heli') {
      heli.rotation.z = -clamp(p.sp / 70, 0, 1) * 0.22; // 速いほど機首を下げる
      heli.rotation.x = -p.bank;                         // 旋回する側へ傾く
      const spin = p.z - groundZ(p.x, p.y) > 3.5  || p.sp > 1 ? 1 : 0.15;
      heli.userData.rotor.rotation.y += 0.9 * spin; heli.userData.tr.rotation.z += 1.2 * spin;
    }
    if (p.mode === 'wreck') { o.models.wreck.rotation.set(0.5, 0, 0.9); }
    o.fire.forEach((sp, k) => {
      const on = p.mode === 'wreck';
      sp.visible = on;
      if (on) { const ph = (now / 1000 + k * 0.37) % 3.7; sp.position.set(Math.sin(k * 7) * 2, 2 + ph * 9, Math.cos(k * 5) * 2); const s = 4 + ph * 4; sp.scale.set(s, s, 1); sp.material.opacity = Math.max(0, 0.7 - ph * 0.18) * (p.z < -2 ? 0 : 1); }
    });
    // 大きさ補正（遠くでも見えるように）
    const dist = camPos.distanceTo(pos);
    const k = state.big ? clamp(dist / 210, 1, 11) : 1;
    o.body.scale.setScalar(k);
    o.top = (p.mode === 'heli' || p.mode === 'wreck' ? 3.2 : 1.9) * k; // 名札の引き出し線をつなぐ高さ
    // 高さ線
    const gz = p.mode === 'heli' && inHole(p.x, p.y) ? groundAt(pos.x, pos.z) : groundZ(p.x, p.y);
    const sp = o.stem.geometry.attributes.position;
    sp.setXYZ(0, pos.x, pos.y, pos.z); sp.setXYZ(1, pos.x, gz + 0.3, pos.z); sp.needsUpdate = true;
    o.ring.position.set(pos.x, gz + 0.35, pos.z); o.ring.scale.setScalar(cam.in ? 0.4 : Math.max(1, k * 0.9));
    o.ring.visible = state.stem && p.z - gz > 4 && p.mode !== 'ride';
    o.stem.visible = state.stem && p.z - gz > 4 && p.mode !== 'ride';
    // 名札の中身（変わったときだけ書き換える）
    const lb = o.lb, st = SHORT[p.state] ? p.state : '';
    if (lb.st !== st) { lb.st = st; lb.sEl.className = 's ' + st; lb.sEl.textContent = SHORT[st] || ''; }
    const al = p.mode === 'wreck' && p.z < 0 ? '沈没' : p.mode === 'heli' || p.mode === 'wreck' ? `${Math.round(p.z)}m` : p.mode === 'diver' ? `水深${Math.max(0, Math.round(-p.z))}m` : p.mode === 'ride' ? '同乗' : HOLE && (inShop(p.x, p.y) ? p.z < Math.min(ROOM.z, gz) - 2 : p.z < gz - 7) && !inHole(p.x, p.y) ? '地下' : '';
    if (lb.al !== al) { lb.al = al; lb.aEl.textContent = al; }
    // 軌跡：0.5秒の決まった刻みで点を置き、先端だけ毎コマ動かす（低速再生で線が遅れて段々に動かないように）
    if (state.trail) {
      const pa = o.trail.geometry.attributes.position, ca = o.trail.geometry.attributes.color, base = Math.floor(t * 2) / 2;
      if (o.lastT !== base) {
        o.lastT = base;
        const c = tmpC.set(colorOf(a)); let n = 0, last = null;
        for (let q2 = 0; q2 < o.NTR - 1; q2++) {
          const pp = actorAt(a, base - (o.NTR - 2 - q2) * 0.5); if (!pp) continue;
          if (last && broken(a, last, pp)) n = 0;
          last = pp;
          pa.setXYZ(n, pp.x - O.x, pp.z, -(pp.y - O.y));
          const f = 0.15 + 0.85 * q2 / (o.NTR - 1); ca.setXYZ(n, 0.0033 + (c.r - 0.0033) * f, 0.0048 + (c.g - 0.0048) * f, 0.0086 + (c.b - 0.0086) * f); n++;
        }
        o.trailN = n; o.trailP = last; ca.setXYZ(n, c.r, c.g, c.b); ca.needsUpdate = true;
      }
      o.trail.geometry.setDrawRange(0, o.trailP && broken(a, o.trailP, p) ? 0 : o.trailN + 1);
      pa.setXYZ(o.trailN, pos.x, pos.y, pos.z); pa.needsUpdate = true;
    }
  }
  // パルス
  let toast = null;
  for (const pu of pulses) {
    const dt = t - pu.e.t, on = dt >= 0 && dt < 9;
    pu.ring.visible = on; if (pu.flash) pu.flash.visible = on && dt < 2.5;
    if (on && (!toast || pu.e.t >= toast.t)) toast = pu.e;
    if (!on) continue;
    const p = eventPos(pu.e), v = V(p.x, p.y, Math.max(p.z, 1));
    const r = Math.min(12 + dt * (pu.e.type === 'attack' ? 26 : 14), camera.position.distanceTo(v) * (cam.in ? 0.1 : 0.22)); // 近くで見ているときに、画面を覆わない大きさまで
    pu.ring.position.copy(v); pu.ring.scale.setScalar(r); pu.ring.material.opacity = Math.max(0, 1 - dt / 9);
    if (pu.flash && pu.flash.visible) { pu.flash.position.copy(v); pu.flash.scale.setScalar(6 + dt * 14); pu.flash.material.opacity = Math.max(0, 0.9 - dt / 2.5); }
  }
  for (const { k, line } of shotsAt) { // 倒れる少し前から4秒だけ見せる
    const dt = t - k.t, p = actorObjs.get(k.by[0]).info, q = actorObjs.get(k.id).info; line.visible = dt > -1 && dt < 4 && !!p && !!q && p.mode !== 'gap' && q.mode !== 'gap'; if (!line.visible) continue;
    const u = V(p.x, p.y, p.z + 1.5), v = V(q.x, q.y, q.z + 1), d = v.clone().sub(u), L = Math.max(0.1, d.length()), m = u.clone().addScaledVector(d, 0.5), w = 1.1 * 2 * Math.tan(camera.fov * Math.PI / 360) * camera.position.distanceTo(m) / view.clientHeight; // 画面で約2ピクセルの太さ
    line.position.copy(m); line.scale.set(w, L, w); line.quaternion.setFromUnitVectors(UP, d.divideScalar(L)); line.material.opacity = 0.95 * clamp((4 - dt) / 2, 0, 1);
  }
  const te = $('toast'); te.hidden = !toast;
  if (toast && te.ev !== toast) { te.ev = toast; te.style.setProperty('--tc', toast.sides.length === 1 ? sideOf(toast.sides[0])[3] : 'var(--ink)'); te.innerHTML = `<div class="tt">${fmt(toast.t)}  ${esc(toast.title)}</div>${killsHtml(toast)}`; }
}

// ---------------------------------------------------------------- 名札の配置
// 全員の名札を必ず出す。重なる所では、空いている場所へずらして引き出し線で本人とつなぐ。
// 一度決めた場所は、ほかの名札とぶつかるまで動かさない（ちらつき防止）
const proj = new THREE.Vector3();
// 名札と「名前の上」の窓は、どちらも spot() で置く。本人からいちばん近い、だれとも重ならない所。角と角を合わせた候補だけを調べれば、いちばん近いすき間が必ず見つかる
const nearOn = (x, y, w, h, ax, ay) => [clamp(ax, x - w / 2, x + w / 2), clamp(ay, y - h / 2, y + h / 2)]; // 四角の上で、本人にいちばん近い点（引き出し線の端）
const side = (ax, ay, bx, by, cx, cy) => (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
const cross = (a, b) => side(a[0], a[1], a[2], a[3], b[0], b[1]) * side(a[0], a[1], a[2], a[3], b[2], b[3]) < 0 && side(b[0], b[1], b[2], b[3], a[0], a[1]) * side(b[0], b[1], b[2], b[3], a[2], a[3]) < 0;
const through = (s, b) => { const x0 = b.x - b.w / 2, x1 = b.x + b.w / 2, y0 = b.y - b.h / 2, y1 = b.y + b.h / 2; return cross(s, [x0, y0, x1, y1]) || cross(s, [x0, y1, x1, y0]); };
// it={x,y:本人, w,h, kx,ky:いまの場所}。busy=重ねてはいけない四角、leads=ほかの人の引き出し線、soft=[x,y,幅,高さ,減点] なるべく隠さない物
function spot(it, busy, leads, soft, B, o) {
  const hw = it.w / 2, hh = it.h / 2, ax = it.x, ay = it.y, G = o.gap, x0 = B[0] + hw, x1 = B[2] - hw, y0 = B[1] + hh, y1 = B[3] - hh, kept = it.kx != null;
  const xs = [ax, ax - hw + 9, ax + hw - 9, ax - hw - o.sideGap, ax + hw + o.sideGap, x0, x1], ys = [ay - hh - o.up, ay, ay + hh + o.down, y0, y1]; if (kept) { xs.push(it.kx); ys.push(it.ky); }
  for (const b of busy) { const m = o.reach; if (Math.abs(b.x - ax) > b.w / 2 + it.w + m || Math.abs(b.y - ay) > b.h / 2 + it.h + m) continue; xs.push(b.x - b.w / 2 - hw - G, b.x + b.w / 2 + hw + G); ys.push(b.y - b.h / 2 - hh - G, b.y + b.h / 2 + hh + G); }
  let best = 1e9, bx = null, by = 0;
  for (const x of xs) if (x >= x0 - 0.5 && x <= x1 + 0.5) for (const y of ys) if (y >= y0 - 0.5 && y <= y1 + 0.5) {
    const dx = Math.max(0, Math.abs(x - ax) - hw), dy = Math.max(0, Math.abs(y - ay) - hh), d = Math.hypot(dx, dy); if (d < 1 && !it.out) continue; // 本人の上にはかぶせない
    let c = d * (it.out ? 0.4 : 1) + (y > ay ? 5 : 0) + Math.abs(x - ax) * 0.04 + (kept ? Math.min(o.stay, 6 * (o.stay > 20) + 0.7 * Math.hypot(x - it.kx, y - it.ky)) * (Math.abs(x - it.kx) + Math.abs(y - it.ky) > 0.5) : 0); if (c >= best) continue;
    let ok = true; for (const b of busy) if (Math.abs(b.x - x) < b.w / 2 + hw + G - 0.6 && Math.abs(b.y - y) < b.h / 2 + hh + G - 0.6) { ok = false; break; }
    if (!ok) continue;
    for (const p of soft) if (p[5] !== it.id && Math.abs(p[0] - x) < hw + p[2] && Math.abs(p[1] - y) < hh + p[3]) { c += p[4]; if (c >= best) break; }
    if (c >= best) continue;
    const me = { x, y, w: it.w, h: it.h }; for (const s of leads) if (through(s, me)) c += o.cross * 0.6;
    if (d > 8 && !it.out) { const s = [ax, ay, ...nearOn(x, y, it.w, it.h, ax, ay)]; for (const q of leads) if (cross(s, q)) c += o.cross; for (const b of busy) if (!b.ui && through(s, b)) c += o.cross * 0.6; }
    if (c < best) { best = c; bx = x; by = y; }
  }
  return bx == null ? null : [bx, by, best];
}
// 縮小したら、枠も線もない小さな色文字にする。1m が何画素に見えるか（真ん中の人の値）で画面全体をまとめて切り替える。
// 全体が縮小中でも手前の人は普通の名札のまま、全体が普通でもごく遠い人は小さくする。入る値と戻る値をずらして、境目のちらつきを防ぐ
const MINI_IN = 0.55, MINI_OUT = 0.65; let zoomedOut = false;
const isMini = (ppm, was) => ppm * (was ? 0.87 : 1) < (view.clientWidth < 520 ? 2.2 : zoomedOut ? 1 : 0.36); // スマホの幅では、かなり寄るまで小さな文字のまま
const PLACE_ORDER = ['yacht', ...(PLACES.labels || []).map((p) => p.id)]; // 簡易表示で残す地名（重なったら PLACES.labels の後ろのものから消す）
let uiRects = [], uiAt = 0;
// 地名：遠いときは小さな文字だけにし、重なるものは出さない。残した地名の場所は、人の名前に空けておく
function layoutPlaces(perM, W2, H2, placed, soft) {
  for (const p of places) {
    p.o.getWorldPosition(proj); const far = camera.position.distanceTo(proj), mini = isMini(perM / far, p.mini); proj.project(camera);
    p.x = (proj.x + 1) / 2 * W2; p.y = (1 - proj.y) / 2 * H2 - (mini ? 9 : 0); p.on = proj.z < 1 && p.x > 0 && p.x < W2 && p.y > 0 && p.y < H2; p.far = (p.near && far > p.near) || ((p.under || p.rim) && p.o.position.y - 8.4 > cam.lid); // 8.4 = 床から名前まで（2.4 + 6）。消した階の名前は出さない
    if (p.rim) p.pin.visible = !cam.in; // 建物の中へ寄っている間は、目印の柱が手前にかぶるので消す
    if (mini !== !!p.mini) { p.mini = mini; p.w = 0; p.el.classList.toggle('mini', mini); }
  }
  const taken = [];
  for (const p of places.slice().sort((a, b) => PLACE_ORDER.indexOf(a.id) - PLACE_ORDER.indexOf(b.id))) {
    let show = !p.far;
    if (show && p.mini && p.on) {
      if (!p.w || !p.hid) { p.w = p.el.offsetWidth || p.w || 40; p.h = p.el.offsetHeight || p.h || 11; }
      show = PLACE_ORDER.includes(p.id) && !taken.some((q) => hits(q, p.x, p.y, p.w, p.h));
      if (show) { const r = { x: p.x, y: p.y, w: p.w, h: p.h, mini: true }; taken.push(r); placed.push(r); }
    }
    else if (p.on && show) { if (!p.w) { p.w = p.el.offsetWidth || 60; p.h = p.el.offsetHeight || 16; } soft.push([p.x, p.y, p.w / 2, p.h / 2, 16]); }
    if (show === !!p.hid) { p.hid = !show; p.el.style.visibility = show ? '' : 'hidden'; }
  }
}
const hits = (a, x, y, w, h, m = 2) => Math.abs(a.x - x) * 2 < a.w + w + m * 2 && Math.abs(a.y - y) * 2 < a.h + h + m;
function layoutLabels(now, dt) {
  const W2 = view.clientWidth, H2 = view.clientHeight, act = [], perM = H2 / (2 * Math.tan(camera.fov * Math.PI / 360));
  if (now - uiAt > 400) {
    uiAt = now; const r = view.getBoundingClientRect();
    uiRects = ['clock', 'tools', 'legend', 'selbar', 'phase'].concat(mode.v === 'float' ? ['fbar'] : []).flatMap((id) => { const e = $(id), k = id === 'tools' ? e.querySelectorAll('button') : id === 'clock' ? e.children : [e]; return [...(k.length ? k : [e])]; })
      .map((e) => e.getBoundingClientRect()).filter((b) => b.width && b.height).map((b) => ({ x: (b.left + b.right) / 2 - r.left, y: (b.top + b.bottom) / 2 - r.top, w: b.width, h: b.height, ui: true }));
  }
  const onAir = new Set(EMBED ? slots.map((s) => s.actor?.id) : []); // いま配信の窓に映っている人
  for (const o of actorObjs.values()) {
    const lb = o.lb; let on = o.root.visible && !lb.hide;
    if (on) {
      proj.copy(o.root.position); proj.y += o.top; proj.project(camera);
      lb.x = (proj.x + 1) / 2 * W2; lb.y = (1 - proj.y) / 2 * H2;
      on = proj.z < 1 && lb.x > -12 && lb.x < W2 + 12 && lb.y > -12 && lb.y < H2 + 12;
    }
    if (on !== lb.on) { lb.on = on; lb.fresh = on; lb.tx = null; lb.el.style.display = on ? '' : 'none'; lb.line.style.display = 'none'; }
    if (!on) continue;
    lb.sel = state.sel === o.a.id; act.push(lb); const air = onAir.has(o.a.id); if (air !== !!lb.air) { lb.air = air; lb.el.classList.toggle('air', air); }
    lb.ppm = perM / camera.position.distanceTo(o.root.position);
  }
  if (act.length) { const m = act.map((l) => l.ppm).sort((a, b) => a - b)[act.length >> 1]; zoomedOut = m < (zoomedOut ? MINI_OUT : MINI_IN); }
  for (const lb of act) {
    const mini = !lb.sel && isMini(lb.ppm, lb.mini);
    if (mini !== !!lb.mini) { lb.mini = mini; lb.tx = null; lb.el.classList.toggle('mini', mini); lb.line.classList.toggle('mini', mini); }
  }
  // 混み具合で文字の大きさを変える
  for (const lb of act) {
    let n = 0; for (const q of act) if (Math.abs(q.x - lb.x) < 130 && Math.abs(q.y - lb.y) < 70) n++;
    const sm = !lb.sel && n >= (lb.sm ? 4 : 5);
    if (sm !== !!lb.sm) { lb.sm = sm; lb.el.classList.toggle('sm', sm); }
  }
  const order = act.sort((p, q) => q.sel * 2 + q.air - p.sel * 2 - p.air), placed = [], leads = [], soft = [], tick = Math.floor(now / 100);
  layoutPlaces(perM, W2, H2, placed, soft);
  for (const q of act) soft.push([q.x, q.y + 5, 4, 6, q.mini ? 3 : 10, q]); // ほかの人の印を隠さない
  for (const u of uiRects) soft.push([u.x, u.y, u.w / 2, u.h / 2, 60]);      // ボタンや時計はよける。本人がその下にいるときは、遠くへ追い出さない
  const own = (lb) => [lb.x, lb.y, ...nearOn(lb.x + lb.tx, lb.y + lb.ty, lb.w, lb.h, lb.x, lb.y)], B = [2, 2, W2 - 2, H2 - 2];
  order.forEach((lb, i) => {
    let bad = lb.tx == null; if (!bad) for (const p of placed) if (hits(p, lb.x + lb.tx, lb.y + lb.ty, lb.w, lb.h, 0)) { bad = true; break; }
    if (bad || (tick + i) % 4 === 0) {
      const keep = lb.tx != null, o = lb.mini ? { gap: 0, up: 1, sideGap: 4, down: 9, reach: 60, cross: 22, stay: 7 } : { gap: 2, up: 3, sideGap: 8, down: 12, reach: 90, cross: 30, stay: 9 };
      const s = spot({ id: lb, x: clamp(lb.x, 0, W2), y: clamp(lb.y, 0, H2), w: lb.w, h: lb.h, kx: keep ? lb.x + lb.tx : null, ky: lb.y + lb.ty }, placed, leads, soft, B, o);
      if (s) { lb.tx = s[0] - lb.x; lb.ty = s[1] - lb.y; } else if (!keep) { lb.tx = 0; lb.ty = -lb.h / 2 - 3; }
    }
    placed.push({ x: lb.x + lb.tx, y: lb.y + lb.ty, w: lb.w, h: lb.h, mini: lb.mini }); leads.push(own(lb));
  });
  const ease = 1 - Math.exp(-dt * 14), px = devicePixelRatio || 1, snap = (v) => Math.round(v * px) / px;
  for (const lb of act) {
    if (lb.fresh) { lb.fresh = false; lb.ox = lb.tx; lb.oy = lb.ty; } else { lb.ox += (lb.tx - lb.ox) * ease; lb.oy += (lb.ty - lb.oy) * ease; }
    lb.el.style.transform = `translate(${snap(lb.x + lb.ox - lb.w / 2)}px,${snap(lb.y + lb.oy - lb.h / 2)}px)`;
    if (lb.z !== lb.sel) { lb.z = lb.sel; lb.el.classList.toggle('sel', lb.sel); }
    const [ex, ey] = nearOn(lb.x + lb.ox, lb.y + lb.oy, lb.w, lb.h, lb.x, lb.y), far = Math.hypot(ex - lb.x, ey - lb.y) > (lb.mini ? 9 : 5);
    lb.line.style.display = far ? '' : 'none';
    if (far) {
      lb.line.setAttribute('x1', lb.x.toFixed(1)); lb.line.setAttribute('y1', lb.y.toFixed(1));
      lb.line.setAttribute('x2', ex.toFixed(1)); lb.line.setAttribute('y2', ey.toFixed(1));
    }
  }
}

// ---------------------------------------------------------------- camera
// 画面の1点の先にある物を探す（回転の中心と、寄っていく先に使う）。人・乗り物 → 客船 → ドーム → 地面・海の順に、いちばん手前を返す
const shipBoxes = [[-60, 0, -9, 60, 8.5, 9], [-38, 8.5, -8, 32, 12, 8], [-16, 12, -7.5, 23, 17.5, 7.5]].map((b) => new THREE.Box3(new THREE.Vector3(b[0], b[1], b[2]), new THREE.Vector3(b[3], b[4], b[5])));
const domeBall = PLACES.domeIsland && new THREE.Sphere(V(PLACES.domeIsland.x, PLACES.domeIsland.y, 0), PLACES.domeIsland.domeR);
const groundAt = (x, z) => { const gx = x + O.x, gy = O.y - z; if (!inHole(gx, gy)) return groundZ(gx, gy); const f = underFloor(gx, gy); return f == null ? 12 : f; };
function pick(ray) {
  let best = null; const see = (point, solid) => { const d = point.distanceTo(ray.origin); if (!best || d < best.d) best = { point: point.clone(), d, solid }; };
  for (const o of actorObjs.values()) {
    if (!o.root.visible) continue;
    const q = o.root.position, d = q.distanceTo(ray.origin); if (d > 3 && ray.distanceToPoint(q) < Math.max(3, d * 0.018) && q.clone().sub(ray.origin).dot(ray.direction) > 0) see(q, true);
  }
  if (yachtObj) {
    const m = yachtObj.matrixWorld.clone().invert(), r = ray.clone().applyMatrix4(m), hit = new THREE.Vector3();
    for (const b of shipBoxes) if (r.intersectBox(b, hit)) see(hit.applyMatrix4(yachtObj.matrixWorld), true);
  }
  const dome = domeBall && ray.intersectSphere(domeBall, new THREE.Vector3()); if (dome && dome.y > 0) see(dome, true);
  // 地面・海：高さの表をたどって、線が最初に下回る所を探す
  const p = ray.origin.clone(); let t = 0;
  for (let i = 0; i < 400 && t < 14000; i++) {
    const h = p.y - groundAt(p.x, p.z);
    if (h <= 0.3) { see(p, false); break; }
    if (ray.direction.y >= 0 && p.y > 260) break;
    t += Math.max(1.5, h * 0.6); p.copy(ray.origin).addScaledVector(ray.direction, t);
  }
  return best;
}
const following = () => { const o = state.follow && state.sel && actorObjs.get(state.sel); return o && o.info ? o.root.position : null; };
const ctl = new CameraControls(camera, view, { pick, ground: groundAt, focus: following, onUser: () => { if (state.cam && !ctl.ptr.size) setCam(false); }, onPan: () => { if (state.follow) setFollow(false); } });
const flyTo = (target, from, dur) => ctl.flyTo(target, from, dur);
// 回転の中心がどこかを、回している間だけ小さな点で見せる
const pivotDot = new THREE.Mesh(new THREE.SphereGeometry(1, 16, 12), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.85, depthTest: false, fog: false }));
pivotDot.renderOrder = 99; pivotDot.visible = false; scene.add(pivotDot);
// data.js の CAMERAS。ship:true のものは、船の中心からのずれで書く
const PRESETS = Object.fromEntries(CAMERAS.map((c) => [c.id, () => { const y = c.ship && YACHT ? yachtAt(state.t) : { x: 0, y: 0 }, f = ([a, b, z]) => V(y.x + a, y.y + b, z); return [f(c.target), f(c.from)]; }]));
PRESETS.deck = () => { const y = yachtAt(state.t); return [V(y.x, y.y, 11), V(y.x + 55, y.y - 75, 62)]; };
function camPreset(name) { setCam(false); const [t, p] = PRESETS[name](); setFollow(false); flyTo(t, p); }
function setFollow(v) { if (v) setCam(false); state.follow = !!(v && state.sel); updateSelBar(); }
let followPrev = null;
// ---- 視点おまかせ：plan.js の SHOTS で決めた「騒がしい場所」の人たちが、ちょうど収まるように寄る。自分で動かしたら切れる
const WIDE = 3; // 引きの強さ。1 で、見せたい人たちが画面の高さいっぱい。まわりの街と、集まってくる人まで入る大きさにしてある
const WIDE_IN = 1.6, OUT_DIR = new THREE.Vector3(0.36, 0.75, 0.56).normalize(); // 店内（map.js の ROOM）にいる人を映すときは、部屋の形が見えるまで寄る。地下（HOLE だけの場面）は広いので、外と同じ
const indoor = (p, pad) => !!ROOM && state.under && inRoom(ROOM, p, pad);
const cam = { id: null, p: new THREE.Vector3(), d: 0, in: false, lid: Infinity, dir: new THREE.Vector3(), best: null, bestZ: 0 }, calm = matchMedia('(prefers-reduced-motion:reduce)');
const shotList = () => (Array.isArray(SHOTS) ? SHOTS : SHOTS && (SHOTS[mode.tempo] || Object.values(SHOTS)[0])) || []; // 配信の窓に合わせてあるので、切り替わる早さごとに別の台本
function setCam(v) { v = !!(v && shotList().length); if (v === !!state.cam) return; state.cam = v; cam.id = null; if (v) setFollow(false); $('t-cam').classList.toggle('on', v); $('t-cam').setAttribute('aria-pressed', v); }
// 何階もある建物で下の階を映すとき、6mより上にある階（床・壁・階段）を消す。残すと、手前に大きくかぶって部屋が見えない
function setLid(z) { if (!ROOM || !underObj || Math.abs(z - cam.lid) < 0.5 || z === cam.lid) return; cam.lid = z; for (const m of underObj.children) m.visible = !(m.userData.z > z - ROOM.z); }
// 店内を見る角度を選ぶ。部屋の向きにそろえた候補のうち、①壁・階段・家具に人が隠れない ②人の並びが画面に大きく収まる ③前の角度から大きく回らない、ものを取る。
// いつも南寄りから見る（場面が変わるたびに北と南が入れ替わると、どこを見ているか分からなくなる）
const camRay = new THREE.Raycaster(), HIDE = 1.1, TURN = 0.55;
const frameOf = (dir, P) => { // その角度で見たときの、画面の横・縦の広がり
  const rx = new THREE.Vector3(0, 1, 0).cross(dir).normalize(), up = dir.clone().cross(rx), X = P.map(([p]) => p.dot(rx)), Y = P.map(([p]) => p.dot(up)), a = Math.min(...X), b = Math.max(...X), c = Math.min(...Y), e = Math.max(...Y);
  return { rx, up, x: (a + b) / 2, y: (c + e) / 2, w: (b - a) / 2, h: (e - c) / 2 };
};
function pickDir(P, now) {
  const seen = underObj.children.filter((m) => m.isMesh && m.visible), home = Math.atan2(-OUT_DIR.z, OUT_DIR.x), W = P.reduce((s, [, k]) => s + k, 0); let best = null;
  for (let q = 0; q < 4; q++) for (const off of [-28, 0, 28]) for (const pitch of [50, 62]) {
    const th = (ROOM.rot + q * 90 + off) * Math.PI / 180, turn = Math.abs(Math.atan2(Math.sin(th - home), Math.cos(th - home))); if (turn > 1.25) continue;
    const c = Math.cos(pitch * Math.PI / 180), dir = new THREE.Vector3(Math.cos(th) * c, Math.sin(pitch * Math.PI / 180), -Math.sin(th) * c), f = frameOf(dir, P); let hid = 0;
    for (const [p, k] of P) { camRay.set(p.clone().setY(p.y + 1.2), dir); camRay.far = 60; const S = new Set(); let o = 1; for (const h of camRay.intersectObjects(seen, false)) if (!S.has(h.object)) { S.add(h.object); o *= 1 - h.object.material.opacity * 0.8; } hid += k * (1 - o); }
    const s = -HIDE * hid / W - Math.max(f.w / camera.aspect, f.h) / 26 - TURN * (now ? now.angleTo(dir) : turn * 0.5) - (pitch > 55 ? 0.06 : 0) - (off ? 0 : 0.05);
    if (!best || s > best.s) best = { s, dir };
  }
  return best.dir;
}
function autoCam(dt) {
  if (!state.cam) return; if (ctl.mode && ctl.moved >= 4) { setCam(false); return; }
  const S = shotList(); let i = 0; while (i + 1 < S.length && S[i + 1][0] <= state.t) i++; const id = S[i][1], o = id === '*' ? null : actorObjs.get(id);
  if (o && !(o.info && o.info.mode !== 'gap')) return; // その人が地図の外なら、いまの場所のまま
  let from, to, d;
  if (!o) { [to, from] = PRESETS[CAMERAS[0].id](); cam.in = false; }
  else {
    const c = o.info, near = [], inn = cam.in = indoor(c, cam.id === id && cam.in ? 4 : 0); // 出入り口を行き来しても、寄ったり引いたりしないように、いちど入ったら4m外へ出るまでは中とみなす
    for (const q of actorObjs.values()) if (q !== o && q.info && q.info.mode !== 'gap') { const g = Math.hypot(q.info.x - c.x, q.info.y - c.y, 2 * (q.info.z - c.z)); if (g < (inn ? 28 : 55) && (!inn || indoor(q.info, 1))) near.push([q.info, 1 - g / 75]); }
    let x = c.x * 2, y = c.y * 2, z = c.z * 2, w = 2; for (const [p, k] of near) { x += p.x * k; y += p.y * k; z += p.z * k; w += k; } x /= w; y /= w; z /= w;
    if (inn) setLid(c.z + 6);
    let r = c.mode === 'heli' ? 48 : c.mode === 'foot' ? 24 : 36; for (const [p] of near) r = Math.max(r, Math.min(58, Math.hypot(p.x - x, p.y - y) + 8));
    d = r * WIDE / Math.min(1, camera.aspect); to = V(x, y, z);
    if (inn) {
      const P = [[c, 2], ...near].map(([p, k]) => [V(p.x, p.y, p.z), k]);
      if (cam.id !== id || !cam.best || Math.abs(c.z - cam.bestZ) > 3.5) { cam.best = pickDir(P, cam.best); cam.bestZ = c.z; } // 映す人か階が変わったときだけ選び直す。映している間に回ると酔う
      const f = frameOf(cam.best, P); to = f.rx.clone().multiplyScalar(f.x).addScaledVector(f.up, f.y).addScaledVector(cam.best, to.dot(cam.best)); // 人の並びの真ん中を、画面の真ん中に
      d = clamp(Math.max(f.w / camera.aspect, f.h) * WIDE_IN + 8, 20 / Math.min(1, camera.aspect), 44 / Math.min(1, camera.aspect));
    } else cam.best = null;
    d /= Math.tan(camera.fov * Math.PI / 360);
  }
  const jump = cam.id !== id || cam.p.distanceTo(to) > 140, k = jump ? 1 : 1 - Math.exp(-dt * 1.3 * Math.max(1, state.playing ? state.speed / 2 : 1));
  cam.id = id; cam.p.lerp(to, k); if (o) { cam.d += (d - cam.d) * k; from = cam.p.clone().addScaledVector(cam.dir.lerp(cam.in ? cam.best : OUT_DIR, k).normalize(), cam.d); } else from.add(cam.p).sub(to);
  if (jump) ctl.flyTo(cam.p, from, calm.matches ? 0.01 : 1.8); else { const fly = ctl.anim; ctl.lookAt(from, cam.p); if (fly) fly.e = { pos: ctl.pos.clone(), yaw: ctl.yaw, pitch: ctl.pitch }; } // 飛んでいる間も行き先を追う（着いた瞬間に跳ばないように）
}
function updateCamera(dt) {
  autoCam(dt); if (!state.cam) cam.in = false; if (!cam.in) setLid(Infinity);
  const f = following();
  if (f) { if (followPrev && followPrev.id === state.sel) ctl.shift(f.clone().sub(followPrev.p)); followPrev = { id: state.sel, p: f.clone() }; } else followPrev = null;
  ctl.update(dt);
  pivotDot.visible = ctl.mode === 'rotate' && ctl.moved >= 4 && !f;
  if (pivotDot.visible) { pivotDot.position.copy(ctl.pivot); pivotDot.scale.setScalar(Math.max(0.15, ctl.pivot.distanceTo(camera.position) * 0.005)); }
}

// ---------------------------------------------------------------- UI: actors
// 編集された切り抜き動画：clip = { id, map: [[時刻 T(…), 動画の何秒目], …] } の表から、いちばん近い場面を開く
function clipUrl(c, t) {
  let v = c.map[0][1];
  c.map.forEach(([t0, sec], i) => { const next = c.map[i + 1]; if (t >= t0) v = sec + Math.min(t - t0, next ? Math.max(0, next[1] - sec - 1) : 20); });
  return vodUrl({ platform: 'youtube', id: c.id }, v);
}
const watchUrl = (a) => a.vod && a.vod.lost !== 'gone' ? vodUrl(a.vod, a.vod.j0 + state.t) : a.clip ? clipUrl(a.clip, state.t) : null;
function actorCard(a) {
  const v = a.vod;
  const link = v ? `<a id="lk-${a.id}" href="${vodUrl(v, v.j0 + state.t)}" target="_blank" rel="noopener" class="btn" title="この時刻から、別のタブで開きます">${v.platform === 'youtube' ? 'YouTube' : 'Twitch'}で開く</a>` : a.clip ? `<a id="lk-${a.id}" href="${watchUrl(a)}" target="_blank" rel="noopener" class="btn">近い場面を動画で開く</a>` : '';
  const can = EMBED && v && !v.locked;
  return `<div class="actor" id="ac-${a.id}" data-id="${a.id}">
    <div class="hd"><i class="dot" style="background:${a.css}"></i><span class="nm">${esc(a.name)}</span><span class="st" id="st-${a.id}"></span>${can ? `<button type="button" class="ib" data-vod="${a.id}" data-nm="${esc(a.name)}"></button>` : ''}<span class="hud" id="hud-${a.id}"></span></div>
    <div class="more"><p id="ro-${a.id}"></p><p class="num" id="nu-${a.id}"></p>
      <div class="btns">${can ? `<button type="button" data-vod="${a.id}"></button>` : ''}${link}<button type="button" data-follow="${a.id}">追尾する</button></div>
      ${v && v.locked ? `<p class="num">${esc(v.locked)}</p>` : ''}
      <details class="ev"><summary>位置と時刻の根拠</summary><ul>${a.evidence.map((x) => `<li>${esc(x)}</li>`).join('')}${v ? `<li>配信の時刻合わせ：${esc(v.calib)}</li>` : ''}</ul></details></div>
  </div>`;
}
function renderActorList() {
  const groups = TEAMS.map(([team, title, sub]) => {
    const list = ACTORS.filter((a) => a.team === team);
    if (!list.length) return '';
    return `<h2 class="grp" style="--tc:${teamColor(list[0])}"${sub ? ` title="${esc(sub)}"` : ''}>${esc(title)}<b>${list.length}</b></h2>${list.map(actorCard).join('')}`;
  }).join('');
  const roster = ROSTER && ROSTER.length ? `<h2 class="grp">3Dに出していない人<b>${ROSTER.length}</b></h2><ul class="roster">${ROSTER.map((r) => {
    const v = r.vod; const link = v ? ` <a href="${vodUrl(v, v.j0 + state.t)}" target="_blank" rel="noopener">配信</a>` : '';
    return `<li><b>${esc(r.name)}</b>${link}<br>${esc(r.note)}</li>`;
  }).join('')}</ul>` : '';
  $('actors').innerHTML = groups + roster;
}
const put = (el, h) => { if (el._h !== h) { el._h = h; el.innerHTML = h; } }; // 変わったときだけ書き換える
function updateActorList() {
  for (const a of ACTORS) {
    const o = actorObjs.get(a.id), p = o.info;
    const st = $('st-' + a.id), hd = $('hud-' + a.id), lk = $('lk-' + a.id);
    if (lk && !lk.hidden) lk.href = watchUrl(a);
    $('ac-' + a.id).classList.toggle('sel', state.sel === a.id);
    if (!p) { put(st, ''); put(hd, 'まだ位置データなし'); put($('nu-' + a.id), ''); continue; }
    const s = p.state;
    const gz = groundZ(p.x, p.y);
    const altTxt = p.mode === 'wreck' && p.z < 0 ? '海中に沈没' : p.mode === 'heli' || p.mode === 'wreck' ? `高度 ${Math.round(p.z)}m（地上から ${Math.round(p.z - gz)}m）` : p.mode === 'diver' ? `水深 ${Math.max(0, Math.round(-p.z))}m` : '';
    put(st, SHORT[s] ? `<span class="s ${s}">${SHORT[s]}</span>` : MODE_JA[p.mode] || '');
    const now = p.hud || ((p.mode === 'ride' || p.mode === 'gap') && p.note) || (s !== 'alive' && p.stNote) || (p.note && p.note !== 'ダウン'); put($('ro-' + a.id), now ? esc(a.role) : ''); // 役割。1行目に出ているときは繰り返さない
    put($('nu-' + a.id), [STATE_JA[s] || s, MODE_JA[p.mode], esc(altTxt), `位置の確かさ：${esc(p.conf || '低')}`].filter(Boolean).join('、'));
    put(hd, esc(p.hud ? `計器 ${fmt(p.hud.at)}：高度 ${p.hud.alt}m ・ 機首 ${Math.round(p.hud.hdg)}° ・ ${p.hud.kph}km/h`
      : (p.mode === 'ride' || p.mode === 'gap') && p.note ? p.note
      : [s !== 'alive' ? p.stNote : '', p.note && p.note !== p.stNote && p.note !== 'ダウン' ? p.note : ''].filter((x, i, L) => x && !(L[1 - i] || '').includes(x)).join('、') || a.role));
  }
  updateSelBar();
}
// 左の一覧を、その人の行が見える所まで送る（ページ全体は動かさない）。
// ブラウザ標準の smooth は描画が重いと行き過ぎることがあるので、描画ループの中で動かす
let listTo = null;
function revealCard(id) {
  const box = $('left'), c = $('ac-' + id); listTo = null; if (!c) return;
  const b = box.getBoundingClientRect(), r = c.getBoundingClientRect();
  if (r.top >= b.top + 4 && r.bottom <= b.bottom - 4) return;
  listTo = clamp(Math.round(box.scrollTop + r.top - b.top - Math.max(12, (b.height - r.height) / 2)), 0, box.scrollHeight - box.clientHeight);
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) { box.scrollTop = listTo; listTo = null; }
}
function scrollList(dt) {
  if (listTo == null) return;
  const box = $('left'), d = listTo - box.scrollTop;
  if (Math.abs(d) < 1.5) { box.scrollTop = listTo; listTo = null; } else box.scrollTop += Math.sign(d) * Math.max(1, Math.abs(d) * (1 - Math.exp(-dt * 11)));
}
let selAt = 0;
function select(id, fly) {
  const prev = following()?.clone(); // 追尾中に別の人へ移るときは、いまの人との距離を引き継ぐ
  state.sel = id; selAt = performance.now(); if (fly) setCam(false);
  const o = actorObjs.get(id); const p = o && (actorAt(o.a, state.t) || o.info); // o.info は1コマ前の物。時刻を動かした直後に選ぶと、前にいた場所へ飛んでしまう
  if (fly && p) {
    const v = V(p.x, p.y, p.z);
    // いまの向きと距離をなるべく保ったまま、その人の正面へ移る（選ぶたびに拡大率が変わらないように）
    const r = view.getBoundingClientRect(), mid = prev || pick(ctl.rayAt(r.left + r.width / 2, r.top + r.height / 2))?.point;
    const dist = prev ? clamp(prev.distanceTo(ctl.pos), 20, 900) : clamp(mid ? mid.distanceTo(ctl.pos) : 320, 240, 600), dir = ctl.dir(ctl.yaw, clamp(ctl.pitch, 0.3, 0.95));
    followPrev = null; flyTo(v, v.clone().addScaledVector(dir, -dist));
    setFollow(true);
  }
  const box = $('left'), top = () => $('ac-' + id).getBoundingClientRect().top, y = top(); // 上で開いていた人が閉じても、押した行がカーソルの下から逃げないように
  updateActorList(); box.scrollTop += top() - y; revealCard(id);
}
function clearSelection() { if (!state.sel) return; state.sel = null; setFollow(false); updateActorList(); }
// もう一度押したら解除（ダブルクリックでは解除しない）
function toggleSelect(id) { if (state.sel === id) { if (performance.now() - selAt > 450) clearSelection(); } else select(id, true); }
// 画面下の「選択中」バー
function updateSelBar() {
  const o = state.sel && actorObjs.get(state.sel), bar = $('selbar'); bar.hidden = !o;
  if (!o) return;
  const a = o.a, p = o.info;
  put($('sb-name'), `<i style="background:${a.css}"></i>${esc(a.name)}`);
  put($('sb-info'), p ? `${p.state === 'alive' ? '' : esc(STATE_JA[p.state] || p.state) + '、'}${esc(p.mode === 'ride' && p.note ? p.note : MODE_JA[p.mode] || '')}${p.mode === 'heli' ? `、高度 ${Math.round(p.z)}m` : ''}` : 'まだ位置データなし');
  $('sb-follow').classList.toggle('on', state.follow); $('sb-follow').setAttribute('aria-pressed', state.follow); put($('sb-follow'), state.follow ? '追尾中' : '追尾する');
  // 窓に出せる人はその場の窓へ。出せない人（限定配信・切り抜きだけ・埋め込めない場所）だけ、別のタブで開く
  const can = EMBED && WATCH.includes(a), lk = $('sb-vod'), wu = can ? null : watchUrl(a), b = $('sb-see'); lk.hidden = !wu; if (wu) { lk.href = wu; put(lk, a.vod && a.vod.lost !== 'gone' ? '別タブで配信' : '別タブで近い場面'); }
  b.hidden = !can; if (can) { const [on, say] = vodSay(a.id), full = !on && mode.v === 'hand' && filled().length >= NSLOT; put(b, full ? '配信を入れ替える' : say); b.title = full ? 'いちばん前に開いた窓と入れ替えます' : ''; }
}

// ---------------------------------------------------------------- UI: events
function renderEvents() {
  $('events').innerHTML = EVENTS.map((e, n) => `<div class="evt k-${e.type}" data-n="${n}">
    <div class="et">${fmt(e.t)}${sidesHtml(e)}</div>
    <div><div class="ex">${esc(e.title)}</div>${killsHtml(e, 'button')}${e.src ? `<div class="es">${esc(e.src)}</div>` : ''}${e.url ? `<div class="es"><a href="${esc(e.url)}" target="_blank" rel="noopener">クリップを開く</a></div>` : ''}</div>
  </div>`).join('');
  const span = SCENE.end - SCENE.start;
  $('marks').innerHTML = EVENTS.map((e, n) => `<span class="k-${e.type}" data-n="${n}" title="${esc([fmt(e.t), e.sides.map((id) => sideOf(id)[1]).join('と'), e.title].filter(Boolean).join(' '))}" style="left:${((e.t - SCENE.start) / span * 100).toFixed(2)}%${e.sides.length ? `;--a:${sideOf(e.sides[0])[3]};--b:${sideOf(e.sides.at(-1))[3]}` : ''}"></span>`).join('');
  let ticks = '';
  const stepT = span > 1800 ? 300 : 120;
  for (let t = SCENE.start; t <= SCENE.end; t += stepT) ticks += `<span${[' ', ' class=o', ' class=p', ' class=o'][Math.round((t - SCENE.start) / stepT) % 4]} style="left:${((t - SCENE.start) / span * 100).toFixed(2)}%">${fmt(t).slice(0, 5)}</span>`;
  $('ticks').innerHTML = ticks;
}
let lastEvt = -1, evtHeld = -1e9;
const PLACE_RX = new RegExp([...new Set((PLACES.labels || []).map((p) => esc(p.name.replace(/（.*）$/, ''))))].sort((x, y) => y.length - x.length).map((s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') || '(?!)', 'g');
const phaseHtml = (s) => esc(s).replace(PLACE_RX, '<em>$&</em>'); // 場所の名前は、3Dの地名と同じ色にする
function updateEvents() {
  let cur = -1;
  EVENTS.forEach((e, n) => { if (e.t <= state.t + 0.5) cur = n; });
  if (cur !== lastEvt) {
    document.querySelectorAll('.evt.now').forEach((x) => x.classList.remove('now'));
    const el = document.querySelector(`.evt[data-n="${cur}"]`);
    if (el) { // 「いま」の出来事が見える所まで、一覧の中だけを送る
      el.classList.add('now');
      const box = $('events'), b = box.getBoundingClientRect(), c = el.getBoundingClientRect();
      if (!(QUIET ? performance.now() - evtHeld < 8000 : box.matches(':hover')) && (c.top < b.top || c.bottom > b.bottom)) box.scrollTop += c.top - b.top - (b.height - c.height) / 2;
    }
    lastEvt = cur;
  }
  let ph = PHASES[0];
  for (const p of PHASES) if (p.t <= state.t) ph = p;
  put($('phase'), phaseHtml(ph.text));
}

// ---------------------------------------------------------------- UI: 配信の窓（4つまで）
const NSLOT = 4, CAST = ACTORS.filter((a) => a.vod && !a.vod.locked), WATCH = [...CAST]; // WATCH は、いま窓に出せる人。見られないと分かった人は外れていく（loseVod）
const newSlot = () => ({ actor: null, player: null, lastSeek: 0, lastCmd: 0, startAt: 0, vt: null, vtAt: 0, lead: 0.7, sought: null, learn: false, raw: false, muted: QUIET, host: null, next: null, isNext: false, pinned: false, since: 0, moved: true });
const slots = Array.from({ length: NSLOT }, newSlot);
const slotBox = (n) => $('videos').children[n];
const filled = () => slots.filter((s) => s.actor);
const pickerHtml = (cur, label) => `<select class="who" aria-label="${label}">${cur ? '' : `<option value="">${label}</option>`}${TEAMS.map(([team, title]) => {
  const list = CAST.filter((a) => a.team === team);
  return list.length ? `<optgroup label="${esc(title)}">${list.map((a) => `<option value="${a.id}"${cur === a.id ? ' selected' : ''}${a.vod.lost ? ' disabled' : ''}>${esc(a.name)}${a.vod.lost ? '（見られません）' : ''}</option>`).join('')}</optgroup>` : '';
}).join('')}</select>`;

const barHtml = (a) => `<span class="dot" style="background:${a.css}"></span>${pickerHtml(a.id, '見る人を切り替える')}${EMBED
  ? '<button type="button" data-act="mute"></button><button type="button" data-act="solo" title="この窓の音だけにする（もう一度で全部の音を出す）">音だけ</button><button type="button" data-act="raw" title="YouTube / Twitch の画面を直接クリックできるようにします（広告や年齢確認が出たとき）">操作</button><button type="button" data-act="pin"></button>' : ''}<button type="button" data-act="close" aria-label="${esc(a.name)}の窓を閉じる" title="閉じる">${ico('x')}</button>`;
function frameSlot(n) { // 陣営の色を枠につける
  const s = slots[n], box = slotBox(n); box.className = 'slot' + (s.actor ? '' : ' vacant') + (COMPACT.matches && layout.big === n ? ' wide' : '');
  if (s.actor) { box.dataset.team = s.actor.team; box.style.setProperty('--tc', teamColor(s.actor)); } else delete box.dataset.team;
}
// 見られないと分かった配信。gone 録画が消えたか限定公開になった / embed 別のタブでなら見られる。選ぶ欄・おまかせ・名前の上から外し、もう窓に出ていたら、その窓で伝える
const lostHtml = (a) => `<div class="link">${a.vod.lost === 'embed' ? `<a target="_blank" rel="noopener" href="${watchUrl(a)}">この時刻から別タブで開く</a><span class="sync">限定公開か、埋め込み禁止のようです</span>` : '<b>この配信は、もう見られません</b><span class="sync">録画が消えたか、限定公開になりました</span>'}</div>`;
function loseVod(a, why) {
  const i = WATCH.indexOf(a); if (i < 0) return; WATCH.splice(i, 1); a.vod.lost = why; planMemo.clear();
  document.querySelectorAll(`.who option[value="${a.id}"]`).forEach((o) => { o.disabled = true; o.textContent = `${a.name}（見られません）`; });
  document.querySelectorAll(`[data-vod="${a.id}"]`).forEach((b) => { b.hidden = true; }); if (why === 'gone' && $('lk-' + a.id)) $('lk-' + a.id).hidden = true;
  $('ac-' + a.id).querySelector('.btns').insertAdjacentHTML('afterend', `<p class="num">${why === 'gone' ? '配信は、録画が消えたか限定公開になり、もう見られません' : '配信は、限定公開か埋め込み禁止のようで、ここでは再生できません'}</p>`);
  const x = $('fpick').querySelector(`input[value="${a.id}"]`); if (x) x.closest('label').remove();
  fl.ids.delete(a.id); if (mode.v === 'float') syncFloats();
  slots.forEach((s, n) => { if (s.next && s.next.actor === a) dropNext(s); if (s.actor === a) renderSlot(n); }); refreshSlots();
}
let probing = false; // 最初に配信を開いたとき、この場面の Twitch を裏でひととおり確かめておく
function probeVods() {
  if (probing) return; probing = true; const by = new Map(WATCH.filter((a) => a.vod.platform === 'twitch').map((a) => [a.vod, a]));
  setTimeout(() => probeTwitch([...by.keys()], (v, ok) => { if (ok) v.seen = true; else loseVod(by.get(v), 'gone'); }).catch(() => {}), 2500);
}
function openPlayer(s, startSec, opt) {
  s.lastSeek = performance.now(); s.moved = false; probeVods();
  s.player = new VodPlayer(s.host, s.actor.vod, startSec, opt);
  s.player.onFail = (code) => { // 削除された（100）・埋め込みが禁止された（101・150）動画など
    if (code === 'gone' || code === 100) return loseVod(s.actor, 'gone'); if (code === 101 || code === 150) return loseVod(s.actor, 'embed');
    if (s.isNext) return; // まだ裏にいる間は、表に出すときに伝える
    const body = s.host.parentNode, t = s.actor.vod.j0 + state.t; s.player.destroy(); s.player = null;
    if (body) body.innerHTML = `<div class="link"><a target="_blank" rel="noopener" href="${vodUrl(s.actor.vod, t)}">この時刻から別タブで開く</a><span class="sync">この配信は、ここでは再生できませんでした</span></div>`;
  };
}
const newHost = (a) => { const d = document.createElement('div'); d.className = 'vp ' + a.vod.platform; d.title = 'クリックで再生・一時停止'; return d; };
function renderSlot(n) {
  const s = slots[n], box = slotBox(n), a = s.actor;
  dropNext(s); if (s.player) { s.player.destroy(); s.player = null; }
  Object.assign(s, { lastSeek: 0, lastCmd: 0, startAt: performance.now(), since: performance.now(), vt: null, vtAt: performance.now(), lead: 0.7, sought: null, learn: false, raw: false, host: null });
  frameSlot(n);
  if (!a) {
    box.innerHTML = `<div class="empty">${pickerHtml('', '見る人を選ぶ')}<span>${EMBED ? '3Dと同じ時刻の配信を、4つまで並べて再生します' : '3Dと同じ場面の配信を、別タブで開けます'}</span></div>`;
    return;
  }
  box.innerHTML = `<div class="bar">${barHtml(a)}</div><div class="body"></div>`;
  const body = box.querySelector('.body');
  if (a.vod.lost) { body.innerHTML = lostHtml(a); paintSlot(n); return; }
  if (EMBED) {
    s.host = newHost(a); body.append(s.host);
    openPlayer(s, a.vod.j0 + state.t, { paused: !(state.playing && state.speed === 1), muted: s.muted });
    paintSlot(n);
  } else {
    body.innerHTML = `<div class="link"><a id="sl-${n}" target="_blank" rel="noopener" href="${vodUrl(a.vod, a.vod.j0 + state.t)}">${fmt(state.t)} の場面を開く</a><span class="sync">ここでは外部プレーヤーを埋め込めないため別タブで開きます</span></div>`;
  }
}
function paintSlot(n) {
  const s = slots[n], box = slotBox(n), b = (k) => box.querySelector(`[data-act="${k}"]`); if (!s.actor || !b('mute')) return;
  b('mute').innerHTML = ico(s.muted ? 'mute' : 'sound'); b('mute').title = s.muted ? '音を出す' : '音を消す'; b('mute').setAttribute('aria-label', b('mute').title);
  b('solo').classList.toggle('on', isSolo(s)); b('solo').hidden = filled().length < 2;
  b('raw').classList.toggle('on', !!s.raw); box.classList.toggle('raw', !!s.raw);
  const auto = mode.v === 'auto'; b('pin').hidden = !auto; b('close').hidden = auto;
  b('pin').classList.toggle('on', s.pinned); b('pin').setAttribute('aria-pressed', s.pinned); b('pin').textContent = s.pinned ? '固定中' : '固定'; b('pin').title = s.pinned ? 'この窓を、おまかせに戻す' : 'この窓だけ、いまの人のままにする';
}
const isSolo = (s) => !s.muted && filled().length > 1 && filled().every((x) => x === s || x.muted);
function setMute(s, m) { s.muted = m; if (s.player) s.player.setMuted(m); }
function setRaw(s, v) { if (s.raw === v) return; s.raw = v; if (s.flt) s.el.classList.toggle('raw', !!v); else paintSlot(slots.indexOf(s)); }

function buildSlots() {
  $('videos').innerHTML = slots.map(() => '<div class="slot"></div>').join('');
  slots.forEach((_, n) => renderSlot(n)); refreshSlots();
}
// 窓の数に合わせて、空きの出し方・一覧のボタン・並べ方を直す
const vodSay = (id) => { // その人の配信が出ているか（おまかせでは固定しているか）と、ボタンの言葉
  const s = slots.find((q) => q.actor && q.actor.id === id), on = mode.v === 'float' ? fl.ids.has(id) : mode.v === 'auto' ? !!(s && s.pinned) : !!s;
  return [on, mode.v === 'float' ? (on ? '名前の上から消す' : '名前の上に出す') : mode.v === 'auto' ? (on ? '固定をはずす' : 'この人に固定') : on ? '配信を閉じる' : '配信を並べる'];
};
function refreshSlots() {
  const n = filled().length, free = slots.findIndex((s) => !s.actor);
  const more = COMPACT.matches ? 3 : 2; // 「もう1つ並べる」を出すのは何窓までか。狭い画面では、空の窓は出さない
  slots.forEach((s, k) => { slotBox(k).hidden = !s.actor && !(mode.v === 'hand' && k === free && (n === 0 || (n === 3 && more < 3))); paintSlot(k); });
  $('addwin').hidden = mode.v !== 'hand' || n < 1 || n > more; if (!$('addwin').hidden) $('addwin').innerHTML = pickerHtml('', 'もう1つ並べる');
  document.querySelectorAll('[data-vod]').forEach((b) => {
    const [on, say] = vodSay(b.dataset.vod), small = b.classList.contains('ib');
    b.classList.toggle('on', on); if (small) { put(b, ico(on ? 'winon' : 'win')); b.setAttribute('aria-label', `${b.dataset.nm}：${say}`); } else b.textContent = say; b.disabled = mode.v === 'hand' && !on && n >= NSLOT;
    b.title = b.disabled ? '4つとも使っています。窓の名前から切り替えられます' : small ? say : '';
  });
  $('main').classList.toggle('hasvid', n > 0);
  if (n >= 3 && layout.mode === 'std' && !layout.chosen && !COMPACT.matches) setLayout('half'); else fitVideos();
}
function putActor(n, id) {
  const a = WATCH.find((x) => x.id === id) || null, dup = a ? slots.findIndex((s, k) => k !== n && s.actor === a) : -1;
  if (dup >= 0) { slots[dup].actor = null; slots[dup].pinned = false; renderSlot(dup); }
  slots[n].actor = a; slots[n].muted = QUIET || (!!a && filled().some(isSolo));
  if (a && COMPACT.matches && layout.tiny) { if (a.vod.platform === 'twitch') layout.big = n; else if (layout.big === n) layout.big = null; } // Twitch は、小さいと止まるので大きく出す
  renderSlot(n); refreshSlots();
  if (a && EMBED && state.speed !== 1) setSpeed(1);
}

// ---- 配信の見かた：hand 自分で選ぶ / auto おまかせ（plan.js の台本で切り替える） / float 名前の上に出す
const mode = { v: 'hand', tempo: !PLAN || PLAN['ふつう'] ? 'ふつう' : Object.keys(PLAN)[0], kept: null };
const PRE = { youtube: 11, twitch: 16 }; // 何秒前から裏で読み込むか。Twitch の始めの文言（10〜12秒）も、裏にいる間に消える
let twLead = 3;                          // Twitch が表に出てから動き出すまでの秒数（実際の値で直していく）
const auto = { t: null, at: 0, settle: 0 };
function dropNext(s) { if (!s.next) return; const x = s.next; s.next = null; if (x.player) x.player.destroy(); x.host.remove(); }
function setMode(v) {
  if (v === mode.v || !EMBED || (v === 'auto' && !PLAN)) return;
  const was = mode.v; mode.v = v;
  if (was === 'float') { closeFloats(); drainPool(); }
  if (v === 'float') { mode.kept = slots.map((s) => (s.actor ? s.actor.id : null)); slots.forEach((s, n) => { s.actor = null; s.pinned = false; renderSlot(n); }); }
  else if (was === 'float' && v === 'hand' && mode.kept) mode.kept.forEach((id, n) => { slots[n].actor = WATCH.find((x) => x.id === id) || null; renderSlot(n); });
  for (const s of slots) { s.pinned = false; if (v !== 'auto') dropNext(s); }
  if (v !== 'hand' && state.speed !== 1) setSpeed(1);
  if (v === 'auto') { setCam(true); slots.forEach((s, n) => { if (n >= PLAN[mode.tempo].length && s.actor) { s.actor = null; renderSlot(n); } }); }
  auto.t = null; auto.settle = 0;
  $('main').classList.toggle('float', v === 'float'); $('fbar').hidden = v !== 'float'; $('floats').hidden = v !== 'float';
  document.querySelectorAll('[data-mode]').forEach((b) => { const on = b.dataset.mode === v; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
  document.querySelectorAll('[data-layout]').forEach((b) => { b.disabled = v === 'float'; });
  $('tempo').hidden = v !== 'auto';
  if (v === 'float') { layout.list = false; openFloats(); } else if (was === 'float') layout.list = layout.mode === 'std';
  autoStep(performance.now()); refreshSlots(); applyLayout();
}
const planTeams = () => { // 「上がA、下がB。」：台本が2陣営2窓ずつのときだけ書く
  const L = PLAN[mode.tempo].map((l) => l[0]), nm = (id) => (TEAMS.find((t) => t[0] === id) || [])[1]; return L.length === 4 && L[0] === L[1] && L[2] === L[3] && L[0] !== L[2] ? `上が${nm(L[0])}、下が${nm(L[2])}。` : '';
};
// 台本どおりに出せないときは、代わりの人を出す。
// ①固定した窓と同じ人・同じ持ち場の味方が来る番：固定した窓に出るはずだった人（台本では、味方の2窓が別の場所になっているので）
// ②配信が見られない人の番と、窓が小さい画面で Twitch の人の番：同じ陣営の YouTube の人のうち、いちばん長く同じ持ち場にいる人（Twitch は小さいと止まるので。大きい窓なら、見られると確かめた Twitch の人も）
const planMemo = new Map(), isTw = (id) => WATCH.find((a) => a.id === id)?.vod.platform === 'twitch';
function planned(P, n, i) {
  const L = P[n], id = L[i][1], pins = slots.map((s, k) => [s, k]).filter(([s, k]) => s.pinned && s.actor && k !== n && P[k] && P[k][0] === L[0] && s.actor.team === L[0]), small = COMPACT.matches && layout.tiny, gone = !WATCH.some((a) => a.id === id), sub = gone || (small && isTw(id));
  if (!pins.length && !small && !gone) return id;
  const key = [mode.tempo, n, i, small, ...pins.map(([s, k]) => k + s.actor.id)].join(); if (planMemo.has(key)) return planMemo.get(key);
  const t0 = L[i][0], t1 = L[i + 1] ? L[i + 1][0] : SCENE.end, up = (p) => p && p.state === 'alive' && p.mode !== 'gap';
  const part = (x, ok) => { const a = ACTORS.find((q) => q.id === x); let c = 0, m = 0; for (let t = t0 + 1; t < t1; t += 4) { m++; if (ok(actorAt(a, t), t)) c++; } return c / m; }; // その区切りのうち、ok な時間の割合
  const near = (x, a) => part(x, (p, t) => { const q = actorAt(a, t); return up(p) && up(q) && samePost(p, q) >= 0.5; });
  const other = new Set(); if (small || gone) P.forEach((M, k) => { if (k !== n) for (let j = 1; j < M.length; j++) if (M[j][0] < t1 && (M[j + 1] ? M[j + 1][0] : SCENE.end) > t0) { other.add(M[j][1]); if (k < n) other.add(planned(P, k, j)); } }); // 同じ時間に、ほかの窓に出る人（代わりの人も）
  const clash = (x) => { const v = WATCH.find((a) => a.id === x)?.vod; return !v || (v.platform === 'twitch' && (small || (gone && !v.seen))) || other.has(x) || pins.some(([s]) => s.actor.id === x || near(x, s.actor) > 0.5); };
  const len = {}; for (const [, k] of pins) for (let j = 1; j < P[k].length; j++) { const d = Math.min(t1, P[k][j + 1] ? P[k][j + 1][0] : SCENE.end) - Math.max(t0, P[k][j][0]); if (d > 0) len[P[k][j][1]] = (len[P[k][j][1]] || 0) + d; }
  if (sub) { const me = CAST.find((a) => a.id === id); for (const a of WATCH) if (a.team === L[0] && !clash(a.id)) len[a.id] = (len[a.id] || 0) + near(a.id, me) * (t1 - t0) + 0.01; }
  const all = [...Object.keys(len).sort((a, b) => len[b] - len[a]), ...WATCH.filter((a) => a.team === L[0]).map((a) => a.id)].filter((x) => !clash(x)), ok = (v) => all.find((x) => part(x, up) > v);
  const to = !clash(id) ? id : ok(0.8) || (sub && ok(0.4)) || (gone && ok(-1)) || id; planMemo.set(key, to); return to;
}
function autoStep(now) {
  if (mode.v !== 'auto') return;
  const P = PLAN[mode.tempo], t = state.t, jumped = auto.t == null || Math.abs(t - auto.t) > 2 + (now - auto.at) / 1000 * 1.5; auto.t = t; auto.at = now;
  if (jumped) { slots.forEach(dropNext); auto.settle = auto.settle === 0 ? 1 : now + 450; auto.cold = true; } // 時刻を飛ばしたら、つまみが落ち着くのを待ってから出し直す
  if (now < auto.settle || (state.playing && state.speed !== 1)) return;
  const cold = auto.cold; auto.cold = false;
  P.forEach((L, n) => {
    const s = slots[n]; if (!s || s.pinned || slotBox(n).contains(document.activeElement) && document.activeElement.matches('select')) return;
    let i = 1; while (i + 1 < L.length && L[i + 1][0] <= t) i++;
    if (cold && L[i + 1] && L[i + 1][0] - t < 8) i++; // すぐ切り替わる所へ飛んだときは、次の人から始める
    const id = planned(P, n, i), nx = L[i + 1] && [L[i + 1][0], planned(P, n, i + 1)], shown = (x) => slots.some((q, k) => k !== n && q.actor && q.actor.id === x), lost = s.actor && s.actor.vod.lost;
    if (!s.actor || (s.actor.id !== id && !(nx && s.actor.id === nx[1] && nx[0] - t < 9))) { // 次の人がもう映っていてよいのは、切り替えの直前だけ（上の cold）
      if (shown(id) || (!cold && !lost && s.actor && now - s.since < 8000)) return; // 固定した窓と同じ人は出さない。出したばかりなら待つ
      if (s.next && s.next.actor.id === id) swapNext(n); else if (cold || lost || !s.actor || !state.playing || !s.next) { s.actor = CAST.find((x) => x.id === id); s.muted = s.actor ? s.muted : QUIET; renderSlot(n); refreshSlots(); }
    } else if (nx && state.playing && s.actor.id !== nx[1] && !s.next && !shown(nx[1])) {
      const a = WATCH.find((x) => x.id === nx[1]); if (a && nx[0] - t < (PRE[a.vod.platform] || 12)) prepNext(n, a, nx[0]);
    }
  });
}
// 次の人を、いまの映像の裏で読み込んでおく。YouTube は音を消して動かしておき、Twitch は隠れていると動かないので、頭出しだけして待つ
function prepNext(n, a, cut) {
  const s = slots[n], x = newSlot(), tw = a.vod.platform === 'twitch'; if (!s.host || !s.host.isConnected) return;
  Object.assign(x, { actor: a, isNext: true, roll: !tw, host: newHost(a), startAt: performance.now(), vtAt: performance.now(), cut }); x.host.classList.add('pre');
  s.host.parentNode.prepend(x.host); s.next = x;
  openPlayer(x, a.vod.j0 + (tw ? cut + twLead : state.t + 2), { paused: false, muted: true });
  if (tw) x.sought = a.vod.j0 + cut + twLead;
}
function swapNext(n) {
  const old = slots[n], s = old.next, now = performance.now(), box = slotBox(n); old.next = null;
  if (old.player) old.player.destroy(); old.host.remove(); slots[n] = s;
  Object.assign(s, { isNext: false, muted: old.muted, since: now, startAt: now, vtAt: now, lastSeek: now, lastCmd: now }); s.host.classList.remove('pre');
  frameSlot(n); box.querySelector('.bar').innerHTML = barHtml(s.actor);
  if (s.player.failed) { s.player.onFail(s.player.failed); } else { s.player.setMuted(s.muted); if (s.actor.vod.platform === 'twitch') { s.player.play(); s.coldAt = now; } }
  refreshSlots();
}

// ---- 名前の上の配信。人の動きに合わせて動き、ほかの配信や画面の部品とは重ならないように押し合う（Twitch は半分隠れると止まる）
const floats = new Map(), fl = { ids: new Set(WATCH.map((a) => a.id)), vol: 0.5, size: null, w: 92, at: 0, seq: 0, main: new Set(), mainAt: 0 };
function openFloats() {
  buildPicker();
  if (COMPACT.matches && layout.tiny && !fl.few) { fl.few = true; findMain(state.t); const yt = WATCH.filter((a) => !isTw(a.id)); fl.ids = new Set([...yt.filter((a) => fl.main.has(a.id)), ...yt].slice(0, 6).map((a) => a.id)); } // スマホでは、見どころの6人から始める
  syncFloats();
}
function closeFloats() { for (const id of [...floats.keys()]) dropFloat(id); const p = $('fpick'); if (p.matches(':popover-open')) p.hidePopover(); }
function dropFloat(id) { const f = floats.get(id); if (!f) return; if (f.player) f.player.destroy(); f.el.remove(); f.line.remove(); floats.delete(id); actorObjs.get(id).lb.hide = false; }
function syncFloats() { // 選んだ人に合わせて足し引きする。枠は先に全部置いて、中の配信は少しずつ読み込む
  for (const id of [...floats.keys()]) if (!fl.ids.has(id)) dropFloat(id);
  for (const a of WATCH) if (fl.ids.has(a.id) && !floats.has(a.id)) addFloat(a);
  $('fcount').textContent = `だれを出す（${fl.ids.size}人）`;
  document.querySelectorAll('#fpick input').forEach((x) => { x.checked = fl.ids.has(x.value); });
}
// 大きさは3段階：2 見どころの人（大きめ） / 1 ふだん / 0 倒れて5秒たった人（ごく小さく）。選んだ人はいつも 2
const autoSize = () => { const n = fl.ids.size; return COMPACT.matches && layout.tiny ? 80 : Math.round((n <= 3 ? 200 : n <= 6 ? 160 : n <= 12 ? 120 : 92) * clamp(view.clientWidth / 1400, 0.8, 1.25)); };
function findMain(t) { // 見どころの人：おまかせの台本でいま映る人と、もうすぐ（または直前に）倒す・倒れる人
  fl.main.clear(); if (PLAN) for (const L of PLAN[mode.tempo]) { let i = 1; while (i + 1 < L.length && L[i + 1][0] <= t) i++; fl.main.add(L[i][1]); }
  for (const e of EVENTS) if (e.type !== 'info' && e.t > t - 5 && e.t < t + 8) for (const id of [...(e.actors || []), ...e.kills.flatMap((k) => k.by)]) fl.main.add(id);
}
function rankOf(a, t) {
  if (state.sel === a.id) return 2; let s = a.states[0]; for (const q of a.states) if (q.t <= t) s = q;
  return SHORT[s.state] && t - s.t > 5 ? 0 : fl.main.has(a.id) ? 2 : 1;
}
function sizeFloat(f) {
  f.rank = rankOf(f.actor, state.t); const w = fl.w;
  f.w = Math.round(f.rank === 2 ? w + clamp(w * 0.75, 50, 90) : f.rank ? (f.out ? Math.max(64, w * 0.75) : w) : clamp(w * 0.55, 46, 70)); if (f.tw) f.w = Math.max(TILE, f.w); f.cap = f.w >= 132 ? 18 : f.rank ? 13 : 11; // 画面の外の人は少し小さく
  f.h = Math.round(f.w * 9 / 16) + f.cap;
}
function addFloat(a) {
  const el = document.createElement('div'); el.className = 'flt'; el.style.setProperty('--c', a.css); el.style.setProperty('--tc', teamColor(a)); el.dataset.id = a.id;
  const line = document.createElementNS('http://www.w3.org/2000/svg', 'line'); line.style.stroke = a.css; $('flines').append(line);
  const f = Object.assign(newSlot(), { actor: a, el, line, flt: true, tw: a.vod.platform === 'twitch', host: newHost(a), startAt: performance.now(), vtAt: performance.now(), n: ++fl.seq, x: null, y: null, tx: null, ty: null, w: 0, h: 0, off: true, st: '' });
  el.innerHTML = `<div class="cap" title="${esc(a.name)}：クリックで選ぶと大きくなる"><i></i><b>${esc(a.name)}</b><span class="s"></span><button type="button" data-f="mute"></button><button type="button" data-f="close" aria-label="${esc(a.name)}の配信を消す" title="この人の配信を消す">${ico('x')}</button></div>`;
  el.prepend(f.host); el.style.visibility = 'hidden'; $('floats').append(el); floats.set(a.id, f); paintFloat(f);
}
function paintFloat(f) { const b = f.el.querySelector('[data-f="mute"]'); b.innerHTML = ico(f.muted ? 'mute' : 'sound'); b.title = f.muted ? '音を出す' : '音を消す'; b.setAttribute('aria-label', f.actor.name + 'の' + b.title); }
function openFloatPlayer(f) { openPlayer(f, f.actor.vod.j0 + state.t, { paused: !(state.playing && state.speed === 1), muted: f.muted, volume: fl.vol }); f.startAt = f.vtAt = performance.now(); }
// Twitch は小さくすると止まるので、見どころの人だけを、画面の12%まで出す。待っている人は名札のまま（選んだのが6人までなら、ずっと出す）
function placeFloats(now, W2, H2) {
  const lo = 4, bottom = H2 - 10, busy = uiRects.map((u) => ({ x: u.x, y: u.y, w: u.w, h: u.h, ui: true })), few = fl.ids.size <= 6, all = W2 * H2, B = [lo, lo, W2 - lo, bottom]; let twArea = 0;
  const order = (f) => (state.sel === f.actor.id ? 0 : f.out ? 5 : f.tw ? 4 : f.rank === 2 ? 1 : f.rank ? 2 : 3), list = [...floats.values()].filter((f) => f.here).sort((p, q) => order(p) - order(q) || p.n - q.n); // 大きい Twitch は後。先に置くと、ほかの全員を遠くへ押し出す
  const soft = []; for (const [id, o] of actorObjs) if (o.root.visible) { // 人そのもの（配信を出していない人は名札も）を、なるべく隠さない
    const f = floats.get(id); proj.copy(o.root.position).project(camera); if (proj.z > 1) continue; const tag = !(f && f.want); soft.push([(proj.x + 1) / 2 * W2, (1 - proj.y) / 2 * H2 - (tag ? 12 : 4), tag ? 24 : 5, tag ? 9 : 6, tag ? 24 : 16, f]);
  }
  const leads = [], done = [];
  for (const f of floats.values()) if (!f.here) f.want = f.wait = false;
  for (const f of list) {
    f.wait = false; if (f.tw && COMPACT.matches && layout.tiny) { f.want = false; f.wait = true; f.retry = 0; continue; }
    if (f.tw && state.sel !== f.actor.id) { const s = f.w * f.h; if (!f.rank || (!few && (f.rank < 2 || f.w > W2 * 0.4 || (twArea && twArea + s > all * 0.12)))) { f.want = false; f.wait = true; f.retry = 0; continue; } }
    if (f.off && now < (f.retry || 0)) { f.want = false; continue; }
    const gx = clamp(f.sx, 0, W2), gy = clamp(f.sy, 0, H2), kept = f.tx != null && f.was === f.out; // 視点が動いても、その人とのずれ方をなるべく変えない。画面の外の人は、端で動かさずに待たせる
    const s = spot({ id: f, x: gx, y: gy, w: f.w, h: f.h, out: f.out, kx: kept ? (f.out ? f.tx : gx + f.ox) : null, ky: f.out ? f.ty : gy + f.oy }, busy, leads, soft, B, { gap: 4, up: 7, sideGap: 10, down: 14, reach: 420, cross: 70, stay: 60 }), bx = s && s[0], by = s && s[1];
    f.want = bx != null; if (!f.want) { f.retry = now + 3000; continue; }
    f.tx = bx; f.ty = by; f.gx = gx; f.gy = gy; f.was = f.out; busy.push({ x: bx, y: by, w: f.w, h: f.h }); if (!f.out) { leads.push([gx, gy, ...nearOn(bx, by, f.w, f.h, gx, gy)]); done.push(f); } else done.push(f);
    if (f.tw) twArea += f.w * f.h;
  }
  untangle(done);
  for (const f of done) { f.ox = f.tx - f.gx; f.oy = f.ty - f.gy; if (f.x != null && Math.hypot(f.tx - f.x, f.ty - f.y) > 110) f.x = null; } // 遠くへ移るときは、ほかの配信の上を横切らないように、その場で移す
}
// 同じ大きさの窓どうしは、入れ替えた方が近い・線がほどけるなら入れ替える
function untangle(L) {
  const lead = (f, x, y) => [f.gx, f.gy, ...nearOn(x, y, f.w, f.h, f.gx, f.gy)], len = (s) => Math.hypot(s[2] - s[0], s[3] - s[1]);
  const cost = (f, x, y, p, q) => { if (f.out) return 0.4 * Math.hypot(x - f.gx, y - f.gy); const s = lead(f, x, y); let c = len(s); for (const o of L) if (o !== p && o !== q && !o.out && cross(s, lead(o, o.tx, o.ty))) c += 70; return c; };
  for (let k = 0; k < 2; k++) for (let i = 0; i < L.length; i++) for (let j = i + 1; j < L.length; j++) {
    const p = L[i], q = L[j]; if (Math.abs(p.w - q.w) > 1 || Math.abs(p.h - q.h) > 1) continue; const X = (a, b) => (!p.out && !q.out && cross(a, b) ? 70 : 0);
    const was = cost(p, p.tx, p.ty, p, q) + cost(q, q.tx, q.ty, p, q) + X(lead(p, p.tx, p.ty), lead(q, q.tx, q.ty)), now = cost(p, q.tx, q.ty, p, q) + cost(q, p.tx, p.ty, p, q) + X(lead(p, q.tx, q.ty), lead(q, p.tx, p.ty));
    if (now < was - 60) [p.tx, p.ty, q.tx, q.ty] = [q.tx, q.ty, p.tx, p.ty];
  }
}
function layoutFloats(now, dt) {
  if (mode.v !== 'float') return;
  const W2 = view.clientWidth, H2 = view.clientHeight; let hid = 0, wait = 0;
  if (fl.size == null) { const w = autoSize(); if (w !== fl.w || !fl.shown) { fl.w = w; fl.shown = true; $('fsize').value = w; } }
  if (now - fl.mainAt > 300) { fl.mainAt = now; findMain(state.t); }
  for (const f of floats.values()) {
    const o = actorObjs.get(f.actor.id); f.here = o.root.visible; if (!f.here) continue;
    sizeFloat(f);
    proj.copy(o.root.position); proj.y += o.top; proj.project(camera); const back = proj.z > 1 ? -1 : 1;
    f.sx = (proj.x * back + 1) / 2 * W2; f.sy = back < 0 ? H2 : (1 - proj.y) / 2 * H2; f.out = back < 0 || f.sx < 0 || f.sx > W2 || f.sy < 0 || f.sy > H2;
  }
  if (now - (fl.placed || 0) > 90) { fl.placed = now; placeFloats(now, W2, H2); }
  const px = devicePixelRatio || 1, snap = (v) => Math.round(v * px) / px, k = 1 - Math.exp(-dt * 7), kw = calm.matches ? 1 : 1 - Math.exp(-dt * 9);
  for (const f of floats.values()) {
    const on = f.here && !!f.want, lb = actorObjs.get(f.actor.id).lb; if (f.here && !on) f.wait ? wait++ : hid++;
    if (on === f.off) { f.off = !on; f.el.style.visibility = on ? '' : 'hidden'; f.line.style.display = on ? '' : 'none'; f.x = f.dw = null; lb.hide = on; if (!on) { f.tx = null; if (f.player) { f.player.release(); f.player.pause(); } } f.startAt = f.vtAt = now; }
    if (!on) continue;
    if (!f.opened && now - fl.at > 200) { fl.at = now; f.opened = true; openFloatPlayer(f); }
    if (f.x == null) { f.x = f.tx; f.y = f.ty; } else { f.x += (f.tx - f.x) * k; f.y += (f.ty - f.y) * k; }
    f.dw = f.dw == null || Math.abs(f.w - f.dw) < 1 ? f.w : f.dw + (f.w - f.dw) * kw; const dw = Math.round(f.dw), dh = Math.round(dw * 9 / 16) + f.cap; // 大きさはすっと変える
    const x = snap(f.x - dw / 2), y = snap(f.y - dh / 2);
    if (x !== f.px || y !== f.py) { f.px = x; f.py = y; f.el.style.transform = `translate(${x}px,${y}px)`; }
    const size = dw + 'x' + dh; if (size !== f.pw) { f.pw = size; f.el.style.width = dw + 'px'; f.el.style.height = dh + 'px'; }
    const look = f.rank + (f.w < 132 ? 's' : ''); if (look !== f.look) { f.look = look; f.el.classList.toggle('big', f.rank === 2); f.el.classList.toggle('dn', !f.rank); f.el.classList.toggle('sm', f.w < 132); }
    if (lb.st !== f.st) { f.st = lb.st; const c = f.el.querySelector('.s'); c.className = 's ' + f.st; c.textContent = SHORT[f.st] || ''; }
    if (f.sel !== (state.sel === f.actor.id)) { f.sel = !f.sel; f.el.classList.toggle('sel', f.sel); }
    if (f.outd !== f.out) { f.outd = f.out; f.el.classList.toggle('out', f.out); f.line.style.visibility = f.out ? 'hidden' : ''; }
    // 線は、画面の中にいる人だけ。画面の外の人は、いる方向を矢印で示す
    if (f.out) { const a = Math.round((Math.atan2(f.sy - f.y, f.sx - f.x) * 180 / Math.PI) / 15) * 15; if (a !== f.ang) { f.ang = a; f.el.style.setProperty('--a', a + 'deg'); } }
    else { const [ex, ey] = nearOn(f.x, f.y, dw, dh, f.sx, f.sy); f.line.setAttribute('x1', ex.toFixed(1)); f.line.setAttribute('y1', ey.toFixed(1)); f.line.setAttribute('x2', f.sx.toFixed(1)); f.line.setAttribute('y2', f.sy.toFixed(1)); }
  }
  const msg = [wait && `Twitchの${wait}人は、${COMPACT.matches && layout.tiny ? 'この幅では出せません' : '見どころで出ます'}`, hid && `入りきらない${hid}人は休み中`].filter(Boolean).join(' ・ '); if ($('fnote').textContent !== msg) $('fnote').textContent = msg;
}
function buildPicker() {
  const box = $('fpick'); if (box.childElementCount) return;
  box.innerHTML = `<div class="row"><button type="button" data-g="all">全員</button>${TEAMS.map(([t, n]) => `<button type="button" data-g="${t}">${esc(n)}だけ</button>`).join('')}<button type="button" data-g="none">全部はずす</button></div><div class="cols">${TEAMS.map(([t, n]) => `<fieldset><legend>${esc(n)}</legend>${WATCH.filter((a) => a.team === t).map((a) => `<label><input type="checkbox" value="${a.id}"><i style="background:${a.css}"></i>${esc(a.name)}${a.vod.platform === 'twitch' ? '<small>Twitch</small>' : ''}</label>`).join('')}</fieldset>`).join('')}</div><p>Twitch の人は、小さくすると止まるので、見どころのときだけ大きめに出ます（選んだのが6人までなら、倒れるまで出ます）。</p>`;
  box.addEventListener('change', (e) => { e.target.checked ? fl.ids.add(e.target.value) : fl.ids.delete(e.target.value); syncFloats(); });
  box.addEventListener('click', (e) => { const b = e.target.closest('[data-g]'); if (!b) return; const g = b.dataset.g; fl.ids = new Set(WATCH.filter((a) => g === 'all' || a.team === g).map((a) => a.id)); syncFloats(); });
}
function bindModes() {
  $('t-cam').hidden = !shotList().length; $('t-cam').addEventListener('click', () => setCam(!state.cam));
  $('modes').hidden = !EMBED || !WATCH.length; document.querySelector('[data-mode="auto"]').hidden = !PLAN;
  $('modes').addEventListener('click', (e) => { const b = e.target.closest('[data-mode]'); if (b) setMode(b.dataset.mode); });
  if (PLAN) $('tempo').innerHTML = Object.keys(PLAN).map((k) => `<option${k === mode.tempo ? ' selected' : ''}>${esc(k)}</option>`).join('');
  $('tempo').addEventListener('change', (e) => { mode.tempo = e.target.value; e.target.blur(); slots.forEach(dropNext); });
  $('fvol').addEventListener('input', (e) => { fl.vol = +e.target.value / 100; $('fvol-n').textContent = e.target.value + '%'; for (const f of floats.values()) if (f.player) f.player.setVolume(fl.vol); });
  $('fsize').addEventListener('input', (e) => { fl.size = fl.w = +e.target.value; });
  if (!('commandForElement' in HTMLButtonElement.prototype)) $('fcount').addEventListener('click', () => $('fpick').togglePopover()); // command 属性に対応していないブラウザ用
  $('floats').addEventListener('click', (e) => {
    const el = e.target.closest('.flt'); if (!el) return; const f = floats.get(el.dataset.id), b = e.target.closest('[data-f]');
    if (!b) { if (e.target.closest('.cap')) toggleSelect(f.actor.id); return; }
    if (b.dataset.f === 'mute') { setMute(f, !f.muted); paintFloat(f); } else { fl.ids.delete(f.actor.id); syncFloats(); }
  });
}
function toggleVod(id) {
  if (mode.v === 'float') { fl.ids.has(id) ? fl.ids.delete(id) : fl.ids.add(id); syncFloats(); refreshSlots(); return; }
  if (mode.v === 'auto') {
    const k = slots.findIndex((s) => s.actor && s.actor.id === id); if (k >= 0) { slots[k].pinned = !slots[k].pinned; if (slots[k].pinned) dropNext(slots[k]); paintSlot(k); refreshSlots(); return; }
    // 入れる窓：同じ陣営の、固定していない窓。同じ持ち場を映している窓があれば、それと入れ替える。全部固定してあれば、いちばん前に固定した窓
    const a = WATCH.find((x) => x.id === id), all = PLAN[mode.tempo].map((L, n) => n), own = all.filter((n) => PLAN[mode.tempo][n][0] === a.team), c = own.length ? own : all, p = actorAt(a, state.t), near = (n) => { const q = slots[n].actor && actorAt(slots[n].actor, state.t); return p && q ? samePost(p, q) : 0; };
    const free = c.filter((q) => !slots[q].pinned).sort((x, y) => near(y) - near(x)), n = free[0] ?? c.sort((x, y) => slots[x].since - slots[y].since)[0]; putActor(n, id); slots[n].pinned = true; paintSlot(n); refreshSlots(); return;
  }
  const k = slots.findIndex((s) => s.actor && s.actor.id === id);
  if (k >= 0) putActor(k, null); else { const f = slots.findIndex((s) => !s.actor); if (f >= 0) putActor(f, id); }
}

// 画面下の「選択中」バーから。4つとも使っていたら、いちばん前に開いた窓と入れ替える
function seeVod(id) {
  if (COMPACT.matches && !vodSay(id)[0]) setTab('vids');
  if (mode.v === 'hand' && filled().length >= NSLOT && !vodSay(id)[0]) putActor(slots.reduce((m, s, k) => (s.since < slots[m].since ? k : m), 0), id); else toggleVod(id);
  updateSelBar();
}

// ---- 画面の分け方：std 3D中心 / half 半分ずつ / big 配信中心。境目はドラッグでも動かせる
const layout = { mode: 'std', list: true, width: null, chosen: false, tab: 'vids', big: null, tiny: false, w: [] }; // tab から後ろは狭い画面用：下に出している物、大きくした窓、窓が Twitch には小さすぎるか、窓ごとの横幅
function applyLayout() {
  if (mode.v === 'float') { $('main').classList.toggle('nolist', !layout.list); $('l-list').classList.toggle('on', layout.list); $('l-list').setAttribute('aria-pressed', layout.list); return; }
  const m = $('main'); m.classList.toggle('nolist', !layout.list);
  if (layout.width) m.style.setProperty('--rw', layout.width + 'px'); else m.style.removeProperty('--rw');
  document.querySelectorAll('[data-layout]').forEach((b) => { const on = b.dataset.layout === layout.mode; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
  $('l-list').classList.toggle('on', layout.list); $('l-list').setAttribute('aria-pressed', layout.list);
  fitVideos();
}
function setLayout(mode) { layout.mode = mode; layout.width = null; layout.list = mode === 'std'; applyLayout(); }
function dragWidth(px) {
  const m = $('main').getBoundingClientRect(), l = layout.list ? $('left').offsetWidth : 0, lo = filled().length >= 3 ? 656 : 345;
  layout.width = Math.round(clamp(px, lo, Math.max(lo, m.width - l - 300))); layout.chosen = true; applyLayout();
}
// 窓の大きさ：16:9 のまま、使える幅と高さにいちばん大きく入る並べ方を選ぶ。
// Twitch は横300pxより小さいと再生が止まるので、TILE を下回らせない
const TILE = 304;
function fitVideos() {
  if (COMPACT.matches) { fitCompact(); return; }
  if (mode.v === 'float') return;
  // 「3D中心」で3窓以上なら、3Dの下に横一列。横一列が入らない幅では「半分ずつ」と同じ置き方にする
  const m = $('main'), many = filled().length >= 3;
  const strip = many && layout.mode === 'std' && m.clientWidth >= 4 * TILE + 48, half = layout.mode === 'half' || (many && layout.mode === 'std' && !strip);
  m.classList.toggle('strip', strip); m.classList.toggle('many', many);
  m.classList.toggle('half', half); m.classList.toggle('big', layout.mode === 'big'); m.classList.toggle('std', layout.mode === 'std' && !half);
  const box = $('videos'), n = [...box.children].filter((x) => !x.hidden).length; if (!n) return;
  const W = box.clientWidth, G = 8, BAR = 34;
  const px = (x, k) => parseFloat(getComputedStyle(x)[k]) || 0, vb = $('vids');
  const head = px(vb, 'paddingTop') + px(vb, 'paddingBottom') + [...vb.children].reduce((q, x) => q + (x === box || x.hidden ? 0 : x.offsetHeight + px(x, 'marginTop') + px(x, 'marginBottom')), 0);
  const H = strip ? m.clientHeight * 0.38 - head : m.clientHeight - head - (layout.mode === 'big' ? 0 : 110);
  let best = null;
  for (const c of strip ? [n] : n === 1 ? [1] : [1, 2]) {
    if (c === 2 && W < 2 * TILE + G) continue;
    const r = Math.ceil(n / c), w = Math.min((W - G * (c - 1)) / c, ((H - G * (r - 1)) / r - BAR) * 16 / 9);
    if (!best || w > best.w + 1) best = { c, w };
  }
  box.style.setProperty('--cols', best.c); box.style.setProperty('--tw', Math.max(Math.min(W, TILE), Math.floor(Math.min(W, best.w))) + 'px');
}
// ---- 狭い画面（COMPACT）：1画面に収める。配信は小さく並べ、押した1つだけを大きくする。一覧を出している間は、1列の小さな帯にして残す
function fitCompact() {
  const app = $('app'), box = $('videos'), open = layout.tab === 'vids', land = LAND.matches, G = 4, BAR = 32, LOW = 20, on = slots.map((_, n) => n).filter((n) => !slotBox(n).hidden), n = on.length;
  $('main').classList.remove('strip', 'half', 'big'); $('main').classList.toggle('many', filled().length > 1);
  if (layout.big != null && !slots[layout.big].actor) layout.big = null;
  $('main').classList.toggle('zoomed', open && (!land || innerHeight < 500) && n > 1 && layout.big != null); // 1つを大きくしている間は、見かたの切り替えをしまって、3Dに場所を残す
  const all = $('vids').clientWidth || layout.all || innerWidth, W = all - 4; layout.all = all; layout.tiny = W < 2 * TILE + G;
  const big = !open ? null : n === 1 && filled().length ? on[0] : layout.big, rest = n - (big != null), cols = Math.max(1, !open ? n : big != null ? rest : Math.min(2, n));
  const room = app.clientHeight - $('vctl').offsetHeight - 4 - (land ? 80 : 136 + Math.max(190, app.clientHeight * 0.36)); // 縦のときは、3Dに高さの36%を残す
  let w = (W - G * (cols - 1)) / cols, bw = 0;
  if (!open) w = Math.min(w, 150); else if (big != null) bw = clamp((room - (rest ? w * 9 / 16 + LOW + G : 0) - BAR) * 16 / 9, Math.min(TILE, W), W);
  else { const r = Math.ceil(n / cols); w = clamp(((room - G * (r - 1)) / r - LOW) * 16 / 9, Math.min(layout.tiny ? 130 : TILE, w), w); }
  box.style.setProperty('--cols', cols); box.style.setProperty('--tw', Math.floor(w) + 'px'); box.style.setProperty('--bw', Math.floor(bw) + 'px');
  slots.forEach((_, k) => { slotBox(k).classList.toggle('wide', k === big); layout.w[k] = land && layout.tab === 'none' ? 0 : k === big ? bw : w; });
}
// 小さすぎて動かない窓・隠れている窓を休ませ、出したときに合わせ直す
function restSlots(now) {
  slots.forEach((s, n) => {
    const off = !!s.actor && COMPACT.matches && (!layout.w[n] || (s.actor.vod.platform === 'twitch' && !s.actor.vod.lost && layout.w[n] < 300)), box = slotBox(n);
    if (box.classList.contains('off') !== off) box.classList.toggle('off', off);
    if (off !== !!s.off) { s.off = off; s.startAt = s.vtAt = now; s.lastSeek = s.lastCmd = 0; }
    if (off && s.player && s.player.ready && now - s.lastCmd > 1000 && s.player.playing()) { s.lastCmd = now; s.player.release(); s.player.pause(); }
  });
}
function setTab(t) {
  layout.tab = t; $('app').dataset.tab = t; document.querySelectorAll('[data-tab]').forEach((b) => { if (b !== $('app')) { b.classList.toggle('on', b.dataset.tab === t); b.setAttribute('aria-pressed', b.dataset.tab === t); } });
  fitVideos(); if (t === 'evs') { lastEvt = -1; evtHeld = -1e9; updateEvents(); } else if (t === 'left' && state.sel) revealCard(state.sel);
}
// 狭い画面では、見かたの切り替えなどを、使う場所の近くへ移す。広い画面に戻ったら、元の場所へ戻す
const HOMES = [['modes', 'vctl'], ['tempo', 'vctl'], ['addwin', 'vctl'], ['fbar', 'vctl'], ['speed', 'disp']].map(([id, to]) => { const mark = document.createComment(id); $(id).before(mark); return [id, to, mark]; });
function arrange() {
  for (const [id, to, mark] of HOMES) if (!COMPACT.matches) mark.after($(id)); else if (id === 'speed') $(to).prepend($(id)); else $(to).append($(id));
  if (COMPACT.matches) fitVideos(); else { slots.forEach((q, n) => { q.off = false; slotBox(n).classList.remove('wide', 'off'); }); applyLayout(); }
  if ($('videos').childElementCount) refreshSlots();
}
function bindLayout() {
  $('tabs').addEventListener('click', (e) => { const b = e.target.closest('[data-tab]'); if (b) setTab(layout.tab === b.dataset.tab ? 'none' : b.dataset.tab); });
  setTab(EMBED && WATCH.length ? 'vids' : 'evs'); arrange(); for (const q of [COMPACT, LAND]) q.addEventListener('change', arrange);
  $('events').addEventListener('pointerdown', () => { evtHeld = performance.now(); }, { passive: true }); $('events').addEventListener('scroll', () => { if (evtHeld > performance.now() - 8000) evtHeld = performance.now(); }, { passive: true });
  document.querySelectorAll('[data-layout]').forEach((b) => b.addEventListener('click', () => { layout.chosen = true; setLayout(b.dataset.layout); }));
  bindModes();
  $('l-list').addEventListener('click', () => { layout.list = !layout.list; applyLayout(); });
  const g = $('gutter'), at = (e) => dragWidth($('main').getBoundingClientRect().right - e.clientX - 4);
  g.addEventListener('pointerdown', (e) => { e.preventDefault(); g.setPointerCapture(e.pointerId); document.body.classList.add('sizing'); });
  g.addEventListener('pointermove', (e) => { if (g.hasPointerCapture(e.pointerId)) at(e); });
  for (const k of ['pointerup', 'pointercancel', 'lostpointercapture']) g.addEventListener(k, () => document.body.classList.remove('sizing'));
  g.addEventListener('dblclick', () => setLayout(layout.mode));
  g.addEventListener('keydown', (e) => { const d = { ArrowLeft: 40, ArrowRight: -40 }[e.key]; if (d) { e.preventDefault(); e.stopPropagation(); dragWidth($('vids').offsetWidth + d); } });
  const ro = new ResizeObserver(fitVideos); ro.observe($('main')); ro.observe($('app'));
  for (const id of ['videos', 'addwin']) $(id).addEventListener('change', (e) => {
    const sel = e.target.closest('.who'); if (!sel || !sel.value) return; sel.blur();
    const n = id === 'videos' ? [...$('videos').children].indexOf(sel.closest('.slot')) : slots.findIndex((s) => !s.actor);
    if (n >= 0) { putActor(n, sel.value); if (mode.v === 'auto') { slots[n].pinned = true; paintSlot(n); } }
  });
  $('videos').addEventListener('click', (e) => {
    const box = e.target.closest('.slot'); if (!box) return;
    const n = [...$('videos').children].indexOf(box), s = slots[n], b = e.target.closest('[data-act]');
    if (!b) {
      if (COMPACT.matches && layout.tab !== 'vids') setTab('vids');
      else if (COMPACT.matches && filled().length > 1) { if (e.target.closest('.body') && !e.target.closest('a')) { layout.big = layout.big === n ? null : n; fitVideos(); } }
      else if (e.target.closest('.vp') && !s.raw) togglePlay();
      return;
    }
    if (b.dataset.act === 'close') putActor(n, null);
    else if (b.dataset.act === 'pin') { s.pinned = !s.pinned; if (s.pinned) dropNext(s); }
    else if (b.dataset.act === 'mute') { const m = !s.muted; if (QUIET && !m) for (const x of filled()) setMute(x, true); setMute(s, m); } // スマホでは、音を出すのは1窓だけ
    else if (b.dataset.act === 'solo') { const off = isSolo(s); for (const x of filled()) setMute(x, off ? false : x !== s); }
    else if (b.dataset.act === 'raw') { setRaw(s, s.raw ? false : 'user'); s.vtAt = performance.now(); }
    slots.forEach((_, k) => paintSlot(k));
  });
}

// ---- 同期：3Dの時計が基準。順調に進んでいる窓を1つ選んで3Dを少しずつ合わせ、ほかの窓は3Dに合わせる
const clk = { s: null, hold: 0 };
function syncVideos(dtReal) {
  if (!EMBED) {
    slots.forEach((s, n) => { const el = $('sl-' + n); if (el && s.actor) { el.href = vodUrl(s.actor.vod, s.actor.vod.j0 + state.t); el.textContent = `${fmt(state.t)} の場面を開く`; } });
    return false;
  }
  const now = performance.now(), run = state.playing && state.speed === 1;
  if (COMPACT.matches) restSlots(now);
  const act = [...slots, ...slots.map((s) => s.next).filter((x) => x && x.roll), ...floats.values()].filter((s) => s.player && s.player.ready && !s.player.priming && !s.off);
  for (const s of act) {
    const v = s.player.time();
    if (v != null && v !== s.vt) { s.vt = v; s.vtAt = now; if (s.raw === 'auto' && run) setRaw(s, false); }
    // 動画側の時刻はとびとびにしか更新されないので、間は時計で補う
    s.pos = s.vt == null ? null : s.vt - s.actor.vod.j0 + (run && s.player.strictPlaying() ? Math.min(1.2, (now - s.vtAt) / 1000) : 0);
  }
  if (!act.length) return false;
  const live = (s) => s.pos != null && s.player.strictPlaying() && now - s.vtAt < 3000 && Math.abs(s.pos - state.t) < 2.5;
  let driver = null, hold = false;
  if (run) {
    driver = act.includes(clk.s) && !clk.s.isNext && live(clk.s) ? clk.s : act.find((s) => !s.isNext && live(s)) || null; clk.s = driver;
    if (driver) {
      const err = driver.pos - (state.t + dtReal); clk.hold = now;
      state.t = clamp(state.t + dtReal * (1 + clamp(err * 0.5, -0.3, 0.3)), SCENE.start, SCENE.end);
      if (state.t >= SCENE.end) setPlaying(false);
    } else hold = now - clk.hold < 6000; // 読み込みの間は3Dも待つ（最長6秒）
  }
  for (const s of act) {
    const target = s.actor.vod.j0 + state.t, playing = s.player.playing();
    // Twitch は止まっている間、頭出しをしても時刻の値が変わらない。止まっているときは、最後に頼んだ位置で考える
    const e = !playing && s.sought != null ? s.sought - target : s.pos == null ? 99 : s.pos - state.t;
    if (run) {
      const stuck = now - s.vtAt > 5000 && now - s.startAt > 5000; // 広告・年齢確認など。元の画面を出して待つ
      if (stuck && !s.raw && !s.isNext) setRaw(s, 'auto');
      if (stuck && s.flt && s.tw && playing && now - s.lastCmd > 6000) { s.player.pause(); s.player.play(); s.lastCmd = now; } // 隠れて止まった Twitch は「再生中」のまま動かないことがある
      if (s.coldAt && playing && s.vt !== s.sought && now - s.vtAt < 200 && s.player.strictPlaying()) { twLead = clamp(twLead * 0.6 + (now - s.coldAt) / 1000 * 0.4, 1, 6); s.coldAt = 0; } // 動き出すまでの時間を覚える
      if (!playing) {
        if (now - s.lastCmd > (stuck ? 8000 : 1500)) { if (!stuck && Math.abs(e) > 1 && now - s.lastSeek > 4000) { s.player.seek(target + 0.3); s.lastSeek = now; } s.player.play(); s.lastCmd = now; }
      } else {
        s.sought = null;
        // 頭出しにかかる時間を覚えて、次はその分だけ先へ飛ぶ
        if (s.learn && now - s.vtAt < 1500 && now - s.lastSeek > 3000) { s.learn = false; if (Math.abs(e) < 6) s.lead = clamp(s.lead - e, 0, 5); }
        // 小さなずれは、飛ばずに再生の速さで追いつく（YouTube だけ）。頭出しは、前の頭出しのあとに動き出してから。続けて飛ぶと読み込みが終わらなくなる
        const moving = s.player.strictPlaying() && now - s.vtAt < 1500, since = now - s.lastSeek, near = s.player.yt && Math.abs(e) < 3; if (moving && since > 600) s.moved = true;
        if (s === driver || !moving || Math.abs(e) < 0.15 || !near) s.player.setRate(1); else if (Math.abs(e) > 0.4) s.player.setRate(e < 0 ? 1.25 : 0.75);
        if (s !== driver && !near && now - s.vtAt < 3000 && Math.abs(e) > 1.2 && since > 3000 && (s.moved || since > 9000)) { s.player.seek(target + s.lead); s.lastSeek = now; s.learn = true; s.moved = false; }
      }
    } else {
      s.startAt = now;
      if (playing) { s.player.pause(); s.lastCmd = now; s.sought = null; }
      else if (Math.abs(e) > 0.5 && now - s.lastSeek > (state.playing ? 1200 : 450)) { s.player.seek(target); s.sought = target; s.lastSeek = now; }
    }
  }
  return !!driver || hold;
}

// ---------------------------------------------------------------- transport
const SPEEDS = [1, 4, 10, 30];
function setSpeed(v) { state.speed = v; document.querySelectorAll('#speed button').forEach((b) => b.classList.toggle('on', +b.dataset.s === v)); }
const allPlayers = () => [...slots, ...slots.map((s) => s.next).filter((x) => x && x.roll), ...[...floats.values()].filter((f) => !f.off)];
function setPlaying(v) { state.playing = v; $('play').innerHTML = ico(v ? 'pause' : 'play'); $('play').setAttribute('aria-label', v ? '一時停止' : '再生'); const now = performance.now(); clk.hold = now; for (const s of allPlayers()) { s.lastCmd = 0; s.startAt = now; if (!s.player) continue; if (v) s.player.release(); else if (!s.player.priming) s.player.pause(); } }
function togglePlay() { if (state.t >= SCENE.end - 0.1) seek(SCENE.start); setPlaying(!state.playing); }
function seek(t) { state.t = clamp(t, SCENE.start, SCENE.end); clk.hold = performance.now(); for (const s of allPlayers()) s.lastSeek = 0; }

function bindUI() {
  $('speed').innerHTML = SPEEDS.map((s) => `<button type="button" data-s="${s}">${s}×</button>`).join('');
  setSpeed(state.speed);
  $('speed').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) setSpeed(+b.dataset.s); });
  $('play').addEventListener('click', togglePlay);
  bindLayout();
  const sl = $('slider'); sl.min = SCENE.start; sl.max = SCENE.end;
  sl.addEventListener('pointerdown', () => { sl.drag = true; }); // つまんでいる間だけ、つまみを再生位置で上書きしない
  for (const n of ['pointerup', 'pointercancel']) addEventListener(n, () => { sl.drag = false; });
  sl.addEventListener('input', () => { seek(+sl.value); });
  $('marks').addEventListener('click', (e) => { const s = e.target.closest('span'); if (s) seek(EVENTS[+s.dataset.n].t - 3); });
  $('events').addEventListener('click', (e) => {
    if (e.target.closest('a')) return;
    const d = e.target.closest('.evt'); if (!d) return;
    const ev = EVENTS[+d.dataset.n], who = e.target.closest('[data-who]'); seek(ev.t - 3); if (who) { select(who.dataset.who, true); return; } if (state.cam) return; // 名前を押したら、その人を追う。視点おまかせのときは、寄るのも任せる
    if (ev.actors && ev.actors.length) select(focusOf(ev), true);
    else camPreset(CAMERAS[0].id);
  });
  $('actors').addEventListener('click', (e) => {
    const vb = e.target.closest('[data-vod]'); if (vb) { toggleVod(vb.dataset.vod); return; }
    const fb = e.target.closest('[data-follow]'); if (fb) { select(fb.dataset.follow, true); return; }
    if (e.target.closest('a,summary,details')) return;
    const c = e.target.closest('.actor'); if (c) toggleSelect(c.dataset.id);
  });
  $('t-cut').hidden = !YACHT;
  document.querySelectorAll('[data-cam]').forEach((b) => b.addEventListener('click', () => camPreset(b.dataset.cam)));
  $('cam-sel').addEventListener('change', (e) => { camPreset(e.target.value); e.target.selectedIndex = 0; e.target.blur(); });
  const tog = (id, key, fn) => $(id).addEventListener('click', () => { state[key] = !state[key]; $(id).classList.toggle('on', state[key]); $(id).setAttribute('aria-pressed', state[key]); fn && fn(); });
  $('sb-follow').addEventListener('click', () => (state.follow ? setFollow(false) : select(state.sel, true)));
  $('sb-see').addEventListener('click', () => seeVod(state.sel));
  $('sb-clear').addEventListener('click', clearSelection);
  for (const n of ['wheel', 'pointerdown']) $('left').addEventListener(n, () => { listTo = null; }, { passive: true }); // 手で送り始めたら任せる
  bindGestures();
  tog('t-trail', 'trail', () => actorObjs.forEach((o) => (o.lastT = null)));
  tog('t-stem', 'stem');
  tog('t-big', 'big');
  tog('t-duo', 'duo', () => { paintColors(); }); $('t-duo').hidden = TEAMS.length < 2;
  $('t-duo').title = `${TEAMS.map((t) => t[1]).join('と')}を、${TEAMS.length}色に分けます。もう一度押すと、人ごとの色に戻ります`; paintColors();
  tog('t-night', 'night'); $('t-night').classList.toggle('on', state.night); if (!SCENE.sky) $('t-night').textContent = '夜';
  $('t-auto').hidden = !SKIPS.length;
  $('t-under').hidden = !HOLE; if (HOLE?.room) { $('t-under').textContent = `${ROOM.name}を見る`; $('t-under').title = '店のまわりの建物を消して、中を見せます'; } tog('t-under', 'under', applyUnder); tog('t-auto', 'auto');
  tog('t-clear', 'clear', applyClear);
  tog('t-cut', 'cut', () => { applyCut(); if (state.cut) { const y = yachtAt(state.t); if (camera.position.distanceTo(V(y.x, y.y, 10)) > 260) camPreset('deck'); } });
  $('about-btn').addEventListener('click', () => $('about').showModal());
  $('about-close').addEventListener('click', () => $('about').close());
  addEventListener('keydown', (e) => {
    if (e.target.closest('input,textarea,select') && e.target.id !== 'slider') return;
    if ($('about').open) return;
    if (e.key === 'Escape') { clearSelection(); return; }
    if (e.code === 'ArrowRight' || e.code === 'ArrowLeft') e.preventDefault();
    if (e.code === 'Space') { e.preventDefault(); togglePlay(); }
    else if (e.code === 'ArrowRight') { seek(state.t + (e.shiftKey ? 30 : 5)); }
    else if (e.code === 'ArrowLeft') { seek(state.t - (e.shiftKey ? 30 : 5)); }
  });
  window.vcr = { seek, state, select, clearSelection, ctl, pick, places, camera, actorObjs, layoutLabels, frame: null, camPreset, setPlaying, slots, putActor, setLayout, layout, mode, setMode, setCam, auto, floats, fl, syncFloats, setTab, planned: (n, i) => planned(PLAN[mode.tempo], n, i), at: (id, t) => actorAt(ACTORS.find((a) => a.id === id), t), yacht: (t) => ({ ...yachtAt(t), h: yachtHeading(t) }) };
  $('mode-chip').hidden = EMBED; $('mode-chip').textContent = '配信は別のタブで開きます';
  // position-area に対応していないブラウザ（Firefox など）では、開いた面をボタンの下へ自分で置く
  if (!CSS.supports('position-area', 'block-end')) for (const [p, b] of [['disp', 'disp-btn'], ['help', 'help-btn']]) $(p).addEventListener('toggle', () => { const q = $(b).getBoundingClientRect(), s = $(p).style; s.top = q.bottom + 4 + 'px'; s.left = clamp(q.right - $(p).offsetWidth, 8, innerWidth - $(p).offsetWidth - 8) + 'px'; });
  const fill = (x) => x.style.setProperty('--p', (x.value - x.min) / (x.max - x.min) * 100 + '%'); // つまみの左側の色
  for (const x of [$('fvol'), $('fsize')]) { fill(x); x.addEventListener('input', () => fill(x)); }
}

// 3Dの面での操作：クリックで選択／何もない所で解除、ピンチは3Dのズームだけに使う
function bindGestures() {
  let tap = null; const touches = new Set();
  view.addEventListener('pointerdown', (e) => {
    if (e.pointerType === 'touch') touches.add(e.pointerId);
    const l = e.target.closest('.lbl');
    tap = e.button === 0 && touches.size < 2 && !e.ctrlKey && !e.shiftKey && !e.metaKey ? { x: e.clientX, y: e.clientY, at: performance.now(), id: l && l.dataset.id } : null;
  });
  addEventListener('pointermove', (e) => { if (tap && Math.hypot(e.clientX - tap.x, e.clientY - tap.y) > 6) tap = null; });
  addEventListener('pointercancel', (e) => { touches.delete(e.pointerId); tap = null; });
  addEventListener('pointerup', (e) => {
    touches.delete(e.pointerId);
    const p = tap; tap = null; if (!p || performance.now() - p.at > 600) return;
    let id = p.id;
    if (!id) { // 名札でなければ、近くの人・乗り物の印を探す
      const r = view.getBoundingClientRect(); let best = 26;
      for (const o of actorObjs.values()) { if (!o.lb.on) continue; proj.copy(o.root.position).project(camera); const d = Math.min(Math.hypot((proj.x + 1) / 2 * r.width - (p.x - r.left), (1 - proj.y) / 2 * r.height - (p.y - r.top)), Math.hypot(o.lb.x - (p.x - r.left), o.lb.y - (p.y - r.top))); if (d < best) { best = d; id = o.a.id; } }
    }
    if (id) toggleSelect(id); else clearSelection();
  });
  // トラックパッドのピンチ（ctrl付きwheel）でページごと拡大されるのを防ぐ。3D画面の上なら、どこでも3Dのズームにする
  const pageZoomed = () => (window.visualViewport ? visualViewport.scale : 1) > 1.01;
  const zoom = (e, deltaY, ctrlKey, deltaMode) => view.dispatchEvent(new WheelEvent('wheel', { deltaY, deltaMode, ctrlKey, clientX: e.clientX, clientY: e.clientY, cancelable: true }));
  document.addEventListener('wheel', (e) => {
    const on3d = stage.contains(e.target);
    if (e.ctrlKey && (on3d || !pageZoomed())) e.preventDefault(); // すでに拡大済みなら、パネルの上で元に戻せるようにしておく
    if (on3d && !view.contains(e.target)) { e.preventDefault(); zoom(e, e.deltaY, e.ctrlKey, e.deltaMode); }
  }, { passive: false });
  // Safari のトラックパッドのピンチは別のイベントで届く
  let gs = 1;
  for (const n of ['gesturestart', 'gesturechange', 'gestureend']) document.addEventListener(n, (e) => {
    const on3d = stage.contains(e.target); if (!on3d && pageZoomed()) return;
    e.preventDefault();
    if (n === 'gesturestart') { gs = e.scale; return; }
    if (n === 'gesturechange' && on3d && !touches.size) { zoom(e, -Math.log(e.scale / gs) / 0.0016, false, 0); gs = e.scale; }
  }, { passive: false });
}

// SCENE.sky = [[時刻, 夜の度合い 0〜1], …]。ゲーム内の空の変化に合わせる。「昼夜の変化」を切ると、いつも昼
const nightAt = (t) => { if (!state.night) return 0; const k = SCENE.sky; if (!k) return 1; if (t <= k[0][0]) return k[0][1]; for (let i = 1; i < k.length; i++) if (t < k[i][0]) return k[i - 1][1] + (k[i][1] - k[i - 1][1]) * (t - k[i - 1][0]) / (k[i][0] - k[i - 1][0]); return k[k.length - 1][1]; };
let lightN = -1;
const mixC = (c, a, b, n) => c.set(a).lerp(tmpC.set(b), n);
function applyLight() {
  const n = nightAt(state.t); if (Math.abs(n - lightN) < 0.01) return; lightN = n;
  const dusk = Math.max(0, 1 - Math.abs(n - 0.5) * 2.4), L = (a, b) => a + (b - a) * n;
  scene.background ||= new THREE.Color();
  mixC(scene.background, 0x9fbad3, 0x070b16, n).lerp(tmpC.set(0xc77a55), dusk * 0.45); scene.fog.color.copy(scene.background);
  hemi.intensity = L(1.0, 0.5); mixC(hemi.color, 0xcfe3ff, 0x6f86c4, n);
  sun.intensity = L(2.0, 0.4); mixC(sun.color, 0xfff1dc, 0xa9c1ff, n).lerp(tmpC.set(0xff9a5c), dusk * 0.6);
  fill.intensity = L(0.35, 0.15);
  mixC(waterMat.color, 0x1a6f95, 0x0b2a40, n);
  bldUniform.value = 0.75 * smooth(0.45, 0.9, n);
  terrainMat.emissiveIntensity = 0.03 * n;
  if (yachtObj) yachtObj.userData.glass.emissive.set(n > 0.5 ? 0x6b4a22 : 0x000000);
}

// ---------------------------------------------------------------- main
// 見出し・凡例・説明文を data.js から入れる
function fillPage() {
  document.title = SCENE.title; $('ttl').innerHTML = `${esc(SCENE.title)}<small>${esc(SCENE.subtitle || '')}${NO_MAP ? '・地図データなし（地面はおおまか）' : FLAT ? '・街は簡略版' : ''}</small>`;
  $('cams').innerHTML = CAMERAS.map((c) => `<button type="button" data-cam="${esc(c.id)}">${esc(c.name)}</button>`).join('');
  $('cam-sel').innerHTML = `<option value="" disabled selected hidden>視点を選ぶ</option>${CAMERAS.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')}`;
  $('legend').innerHTML = (TEAMS.map(([, name, , color]) => `<span><i style="background:${esc(color)}"></i>${esc(name)}</span>`).join(''));
  $('about-body').innerHTML = (FLAT ? `<h3>街の表示について</h3>
<p>いま出ている街は、公開用の簡略版です。道路・海・建物の輪郭は GTA5 の平面の地図から写し、画像とゲームの3Dの形は入れていません。建物の高さは、屋上に人が立っていた所はその高さに合わせ、ほかは真上から見た写真の影の長さから計算したおおよそです。坂は、車や人が通った所の高さからのおおまかな形です。下の説明にある「建物の形」「地面の高さ」「床の形」は、作った人が手元で見ている版のことです。</p>
<p>非公式のファン作品で、お金は稼いでいません。Grand Theft Auto V の権利は Rockstar Games に、各配信の権利は配信者にあります。</p>
` : '') + ABOUT;
}
async function main() {
  fillPage();
  cls = await decodeMask(); await decodeTerrain(); await decodeRoofs();
  hgt = buildHeights();
  resolveTracks();
  await buildDetail(); buildTerrain();
  buildBuildings();
  buildLandmarks();
  if (YACHT) yachtObj = buildYacht();
  if (HOLE) { underObj = HOLE.room ? buildRoom(ROOM, V, heightAt) : buildUnder(await loadUnder(), V, HOLE, groundZ); buildProps(HOLE.room ? scene : underObj); scene.add(underObj); } else buildProps(scene);
  buildActors();
  buildPulses();
  renderActorList();
  renderEvents();
  buildSlots();
  bindUI();
  applyUnder(); applyClear();
  resize();
  const [tg, cp] = PRESETS[CAMERAS[0].id]();
  ctl.lookAt(cp, tg); ctl.snap();
  $('loading').remove();
  let last = performance.now(), uiT = 0, barAt = '';
  function frame(now) {
    const dt = clamp((now - last) / 1000, 0, 0.1); last = now;
    autoStep(now); const driven = syncVideos(dt);
    if (!state.playing || driven) $('ff').hidden = true;
    if (state.playing && !driven) {
      const sk = state.auto && SKIPS.find((q) => state.t >= q[0] && state.t < q[1]);
      state.t += dt * (sk ? Math.max(state.speed, Math.min(sk[2], state.speed * 8)) : state.speed); $('ff').hidden = !sk;
      if (state.t >= SCENE.end) { state.t = SCENE.end; setPlaying(false); }
    }
    applyLight(); update(state.t, now);
    updateCamera(dt);
    renderer.render(scene, camera);
    labelR.render(scene, camera);
    $('tm').textContent = fmt(state.t); $('tread').textContent = fmt(state.t);
    if (!$('slider').drag) $('slider').value = state.t; const sp = ((state.t - SCENE.start) / (SCENE.end - SCENE.start) * 100).toFixed(2) + '%'; if (sp !== barAt) $('slider').style.setProperty('--p', barAt = sp);
    if (now - uiT > 200) { uiT = now; updateActorList(); updateEvents(); }
    layoutLabels(now, dt); layoutFloats(now, dt); scrollList(dt);
  }
  window.vcr.frame = frame;
  function loop(now) { try { frame(now); } catch (e) { console.error(e); } requestAnimationFrame(loop); }
  requestAnimationFrame(loop);
}
main().catch((e) => { const l = $('loading'); if (l) l.textContent = '読み込みに失敗しました: ' + e.message; console.error(e); });
}
