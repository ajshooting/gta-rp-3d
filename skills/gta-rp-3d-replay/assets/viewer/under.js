// 地下の立体と、「地下を見る」ための地表の透かし
import * as THREE from 'three';
import { UNDER, NO_MAP } from './scene.js';

const inflate = async (s, A) => new A(await new Response(new Blob([Uint8Array.from(atob(s), (c) => c.charCodeAt(0))]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer());
const undelta = (a, n, k) => { const o = new Float32Array(n * k); for (let c = 0; c < k; c++) { let v = 0; for (let i = 0; i < n; i++) { v = (v + a[c * n + i]) << 16 >> 16; o[i * k + c] = v / 64; } } return o; };

// 区画の色と壁の高さは UNDER の zones に入っている（floor.py の --zones）
const ZONES = (UNDER?.zones || []).map((z) => ({ color: z.color || '#8c8a6a', wall: z.wall || 6 }));

let G = null; // 高さを引くための升（2m）
const key = (x, y) => Math.floor(x / 2) * 4096 + Math.floor(y / 2);
export function underFloor(x, y, near = null) { // その地点の地下の床の高さ。床がなければ null
  if (!G) return null;
  let best = null, bd = 1e9;
  for (let r = 0; r <= 1 && best == null; r++) for (let i = -r; i <= r; i++) for (let j = -r; j <= r; j++) for (const z of G.get(key(x + i * 2, y + j * 2)) || []) { const d = near == null ? z : Math.abs(z - near); if (d < bd) { bd = d; best = z; } }
  return best;
}

export async function loadUnder() {
  if (!UNDER && NO_MAP) return null; // 地図データを入れていないとき。穴だけを見せる
  if (!UNDER) throw new Error('HOLE があるのに、map.js に UNDER がありません');
  const [nd, zn, td, wl] = await Promise.all([inflate(UNDER.nodes, Int16Array), inflate(UNDER.zone, Uint8Array), inflate(UNDER.tri, Int16Array), inflate(UNDER.walls, Int16Array)]);
  const P = undelta(nd, UNDER.n, 3), Wp = undelta(wl, UNDER.wn, 3), I = new Uint32Array(td.length); let v = 0;
  for (let i = 0; i < td.length; i++) { v += td[i]; I[i] = v; }
  for (let i = 0; i < UNDER.n; i++) P[i * 3 + 1] += UNDER.y0;
  for (let i = 0; i < UNDER.wn; i++) Wp[i * 3 + 1] += UNDER.y0;
  G = new Map();
  for (let i = 0; i < UNDER.n; i++) { const k = key(P[i * 3], P[i * 3 + 1]), z = P[i * 3 + 2], a = G.get(k); if (!a) G.set(k, [z]); else if (a.every((q) => Math.abs(q - z) > 1.5)) a.push(z); }
  return { P, zone: zn, I, Wp };
}

export function buildUnder(D, V, hole, groundZ) {
  const g = new THREE.Group(); if (D) buildFloor(g, D, V); buildPit(g, V, hole, groundZ);
  return g;
}
function buildFloor(g, D, V) {
  const n = D.zone.length, pos = new Float32Array(n * 3), col = new Float32Array(n * 3), c = new THREE.Color();
  for (let i = 0; i < n; i++) {
    const x = D.P[i * 3], y = D.P[i * 3 + 1], z = D.P[i * 3 + 2], p = V(x, y, z), h = Math.sin(x * 12.99 + y * 78.23) * 43758.5; pos.set([p.x, p.y, p.z], i * 3);
    c.set(ZONES[D.zone[i]].color).multiplyScalar(0.9 + 0.2 * (h - Math.floor(h))); col.set([c.r, c.g, c.b], i * 3);
  }
  const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.BufferAttribute(pos, 3)); geo.setAttribute('color', new THREE.BufferAttribute(col, 3)); geo.setIndex(new THREE.BufferAttribute(D.I, 1)); geo.computeVertexNormals();
  const floorMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.95, side: THREE.DoubleSide, emissive: 0xffffff, emissiveIntensity: 0 });
  floorMat.onBeforeCompile = (sh) => { sh.fragmentShader = sh.fragmentShader.replace('#include <emissivemap_fragment>', 'totalEmissiveRadiance = vColor * 0.42;'); };
  g.add(new THREE.Mesh(geo, floorMat));
  // 壁：床のふちを立ち上げた半透明の面
  const wp = [], wc = [], wi = [], ep = []; let o = 0;
  const zoneAt = (x, y, z) => { let b = 0, bd = 1e9; for (let i = 0; i < n; i += 3) { const d = (D.P[i * 3] - x) ** 2 + (D.P[i * 3 + 1] - y) ** 2 + 4 * (D.P[i * 3 + 2] - z) ** 2; if (d < bd) { bd = d; b = D.zone[i]; } } return b; };
  for (const len of UNDER.wl) {
    for (let k = 0; k < len; k++) {
      const q = (o + k) * 3, x = D.Wp[q], y = D.Wp[q + 1], z = D.Wp[q + 2], zn = zoneAt(x, y, z), a = V(x, y, z), h = ZONES[zn].wall; c.set(ZONES[zn].color).lerp(new THREE.Color(0xffffff), 0.25);
      wp.push(a.x, a.y, a.z, a.x, a.y + h, a.z); wc.push(c.r, c.g, c.b, 0.6, c.r, c.g, c.b, 0.06);
      if (k) { const i = (o + k) * 2; wi.push(i - 2, i, i - 1, i - 1, i, i + 1); const b = V(D.Wp[q - 3], D.Wp[q - 2], D.Wp[q - 1]); ep.push(a.x, a.y + 0.15, a.z, b.x, b.y + 0.15, b.z); }
    }
    o += len;
  }
  const wg = new THREE.BufferGeometry(); wg.setAttribute('position', new THREE.Float32BufferAttribute(wp, 3)); wg.setAttribute('color', new THREE.Float32BufferAttribute(wc, 4)); wg.setIndex(wi);
  const wall = new THREE.Mesh(wg, new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, side: THREE.DoubleSide, depthWrite: false })); wall.renderOrder = 1; g.add(wall);
  const eg = new THREE.BufferGeometry(); eg.setAttribute('position', new THREE.Float32BufferAttribute(ep, 3));
  g.add(new THREE.LineSegments(eg, new THREE.LineBasicMaterial({ color: 0xffe9c8, transparent: true, opacity: 0.55 })));
}
function buildPit(g, V, hole, groundZ) { // 地表をくり抜いた穴の側面と底
  const pit = new THREE.Group(), N = 96, sp = [], sc = [], si = [];
  for (let k = 0; k <= N; k++) {
    const a = k / N * Math.PI * 2, x = hole.x + Math.cos(a) * hole.r, y = hole.y + Math.sin(a) * hole.r, top = V(x, y, Math.max(1, groundZ(x, y))), bot = V(x, y, 1);
    sp.push(top.x, top.y, top.z, bot.x, bot.y, bot.z); sc.push(0.075, 0.066, 0.06, 0.012, 0.014, 0.02); if (k) { const i = k * 2; si.push(i - 2, i, i - 1, i - 1, i, i + 1); }
  }
  const sg = new THREE.BufferGeometry(); sg.setAttribute('position', new THREE.Float32BufferAttribute(sp, 3)); sg.setAttribute('color', new THREE.Float32BufferAttribute(sc, 3)); sg.setIndex(si);
  pit.add(new THREE.Mesh(sg, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide })));
  const disc = new THREE.Mesh(new THREE.CircleGeometry(hole.r, 96).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: 0x090b10 })); disc.position.copy(V(hole.x, hole.y, 1)); pit.add(disc);
  g.add(pit); g.userData = { pit };
}

// 地表の材質に「円の中だけ消す（面）」「円の中だけ薄く残す（影）」を足す
export function cutMaterial(mat, uni, ghost, squash = false, box = null) { // squash: 穴のまわりの建物を低くして、視界をあける。box: 円のかわりに、向きのある四角 { x, y（中心）, w, h（半分の幅）, c, s（向き） }
  const prev = mat.onBeforeCompile;
  mat.onBeforeCompile = (sh, r) => {
    prev && prev(sh, r);
    sh.uniforms.uHole = uni;
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vCut; uniform vec4 uHole;\n#if defined(BLOCKS) && !defined(HAS_BLD)\nattribute vec3 aBld;\n#endif')
      .replace('#include <begin_vertex>', squash ? `#include <begin_vertex>
        #ifdef BLOCKS
          vec3 sq = vec3(aBld.xz, aBld.y);
        #else
          vec3 sq = vec3(instanceMatrix[3].xz, -0.5);
        #endif
        transformed.y = (transformed.y - sq.z) * mix(1.0, mix(0.16, 1.0, smoothstep(uHole.z, uHole.z + 420.0, distance(sq.xy, uHole.xy))), uHole.w) + sq.z;` : '#include <begin_vertex>')
      .replace('#include <fog_vertex>', `#include <fog_vertex>
        vec4 cw = vec4(transformed, 1.0);
        #ifdef USE_INSTANCING
          cw = instanceMatrix * cw;
        #endif
        vCut = (modelMatrix * cw).xyz;`);
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform vec4 uHole; varying vec3 vCut;')
      .replace('#include <clipping_planes_fragment>', `#include <clipping_planes_fragment>
        ${box ? `vec2 bd = vCut.xz - vec2(${box.x.toFixed(2)}, ${box.y.toFixed(2)}); bd = abs(vec2(dot(bd, vec2(${box.c.toFixed(5)}, ${box.s.toFixed(5)})), dot(bd, vec2(${(-box.s).toFixed(5)}, ${box.c.toFixed(5)}))));
        float inHole = uHole.w * step(bd.x, ${box.w.toFixed(2)}) * step(bd.y, ${box.h.toFixed(2)});` : 'float inHole = uHole.w * step(distance(vCut.xz, uHole.xy), uHole.z);'}
        if (inHole ${ghost ? '<' : '>'} 0.5) discard;`);
  };
  mat.customProgramCacheKey = () => (ghost ? 'ghost' : 'cut') + (box ? 'box' : '') + (mat.userData.kind || '');
  return mat;
}
