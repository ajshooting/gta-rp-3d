// 建物の形（壁がまっすぐな多角形の柱）。blocks.js のデータ（scripts/blocks.py が作る）→ 1つにまとめた形。
// 1本 = [棟, 高さ, 傾きx, 傾きy, 下の高さ, 輪の数, (点の数, 最初のx, 最初のy, 差…)…]。長さは10cm単位、傾きは1/1000。1つ目の輪が外側、残りは穴
import * as THREE from 'three';

export async function loadBlocks(D) {
  const bin = Uint8Array.from(atob(D.b64), (c) => c.charCodeAt(0));
  const d = new Int16Array(await new Response(new Blob([bin]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer()), out = [];
  for (let p = 0; p < d.length;) {
    const b = { id: d[p], z: d[p + 1] / 10, gx: d[p + 2] / 1000, gy: d[p + 3] / 1000, base: d[p + 4] === -9999 ? null : d[p + 4] / 10, rings: [] }, n = d[p + 5]; p += 6;
    for (let r = 0; r < n; r++) {
      const m = d[p++], ring = []; let x = 0, y = 0;
      for (let k = 0; k < m; k++) { x += d[p++]; y += d[p++]; ring.push([D.X0 + x / 10, D.Y1 + y / 10]); }
      b.rings.push(ring);
    }
    const o = b.rings[0]; b.x = o.reduce((s, q) => s + q[0], 0) / o.length; b.y = o.reduce((s, q) => s + q[1], 0) / o.length; out.push(b);
  }
  return out;
}

const area = (r) => { let s = 0; for (let i = 0, j = r.length - 1; i < r.length; j = i++) s += r[j][0] * r[i][1] - r[i][0] * r[j][1]; return s / 2; };
// 壁と屋根を1つの形にまとめる（描く命令は1回で済む）。aBld = 柱の中心と下の高さ（遠近の濃さと、穴のまわりで低くするのに使う）
export function blockGeometry(blocks, V, heightAt, colorOf) {
  let nv = 0, ni = 0; for (const b of blocks) { b.n = b.rings.reduce((s, r) => s + r.length, 0); nv += b.n * 5; ni += b.n * 6 + (b.n + 2 * b.rings.length) * 3; }
  const pos = new Float32Array(nv * 3), nor = new Int8Array(nv * 4), col = new Uint8Array(nv * 4), bld = new Float32Array(nv * 3), idx = new Uint32Array(ni); let v = 0, i = 0;
  for (const b of blocks) {
    let g = Infinity; for (const [x, y] of b.rings[0]) g = Math.min(g, heightAt(x, y));
    const base = b.base ?? g - 4, z0 = Math.max(b.z, g + 2.5), top = (x, y) => Math.max(z0 + b.gx * (x - b.x) + b.gy * (y - b.y), base + 1), c = colorOf(b, z0).map((q) => Math.round(Math.min(1, q) * 255)), o = V(b.x, b.y, base);
    const put = (x, y, z, nx, ny, nz) => { const p = V(x, y, z); pos.set([p.x, p.y, p.z], v * 3); nor.set([nx * 127, ny * 127, nz * 127], v * 4); col.set(c, v * 4); bld.set([o.x, o.y, o.z], v * 3); return v++; };
    b.rings.forEach((r, k) => { // 壁。外側の輪は外向き、穴は内向き
      const s = (area(r) > 0) === (k === 0) ? 1 : -1;
      for (let q = 0; q < r.length; q++) {
        const [ax, ay] = r[q], [bx, by] = r[(q + 1) % r.length], l = Math.hypot(bx - ax, by - ay) || 1, nx = s * (by - ay) / l, ny = -s * (bx - ax) / l;
        const a = put(ax, ay, base, nx, 0, -ny); put(bx, by, base, nx, 0, -ny); put(bx, by, top(bx, by), nx, 0, -ny); put(ax, ay, top(ax, ay), nx, 0, -ny);
        idx.set(s > 0 ? [a, a + 1, a + 2, a, a + 2, a + 3] : [a, a + 2, a + 1, a, a + 3, a + 2], i); i += 6;
      }
    });
    const flat = b.rings.flat(), at = v; for (const [x, y] of flat) put(x, y, top(x, y), 0, 1, 0); // 屋根
    const P = b.rings.map((r) => r.map(([x, y]) => new THREE.Vector2(x, y)));
    for (const [p, q, r] of THREE.ShapeUtils.triangulateShape(P[0], P.slice(1))) {
      const A = flat[p], B = flat[q], C = flat[r], up = (B[0] - A[0]) * (C[1] - A[1]) - (B[1] - A[1]) * (C[0] - A[0]) > 0;
      idx[i++] = at + p; idx[i++] = at + (up ? q : r); idx[i++] = at + (up ? r : q);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3)); geo.setAttribute('normal', new THREE.BufferAttribute(nor, 4, true));
  geo.setAttribute('color', new THREE.BufferAttribute(col, 4, true)); geo.setAttribute('aBld', new THREE.BufferAttribute(bld, 3)); geo.setIndex(new THREE.BufferAttribute(idx.subarray(0, i), 1));
  return geo;
}
