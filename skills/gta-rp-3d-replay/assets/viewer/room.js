// 店内など、地上の建物の中を見せる（map.js の ROOM）。建物は円の中だけ透かし、床・低い壁・家具を置く
import * as THREE from 'three';

// 部屋の座標（建物の向きにそろえた m）→ ゲームの座標
export const roomToWorld = (R, x, y) => { const a = R.rot * Math.PI / 180, c = Math.cos(a), s = Math.sin(a); return [R.x + c * x - s * y, R.y + s * x + c * y]; };
export const roomHole = (R) => { const [x, y] = roomToWorld(R, R.cut.x, R.cut.y); return { x, y, r: R.cut.r, room: true }; };

export function buildRoom(R, V) {
  const g = new THREE.Group(); g.position.copy(V(R.x, R.y, R.z)); g.rotation.y = R.rot * Math.PI / 180;
  const mats = new Map(), M = (c) => { if (!mats.has(c)) mats.set(c, new THREE.MeshStandardMaterial({ color: c, roughness: 0.85, emissive: c, emissiveIntensity: 0.32 })); return mats.get(c); }; // 夜でも見えるように、少し自分で光らせる
  const box = (x, y, w, d, h, mat, z = 0, rot = 0) => { const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat); m.position.set(x, z + h / 2, -y); m.rotation.y = rot * Math.PI / 180; g.add(m); return m; };
  for (const a of R.areas) {
    const m = new THREE.Mesh(new THREE.ShapeGeometry(new THREE.Shape(a.pts.map(([x, y]) => new THREE.Vector2(x, y)))).rotateX(-Math.PI / 2), M(a.color)); m.position.y = 0.04 + (a.up || 0); g.add(m);
  }
  const wm = new THREE.MeshBasicMaterial({ color: 0xd8d2c4, transparent: true, opacity: 0.34, depthWrite: false }), tm = new THREE.MeshBasicMaterial({ color: 0xf2ede0 }), dm = new THREE.MeshBasicMaterial({ color: 0xf0c850 });
  const run = ([x0, y0, x1, y1], h, t, mat, z = 0) => { const m = box((x0 + x1) / 2, (y0 + y1) / 2, Math.hypot(x1 - x0, y1 - y0) + t, t, h, mat, z, Math.atan2(y1 - y0, x1 - x0) * 180 / Math.PI); m.renderOrder = mat.transparent ? 1 : 0; };
  for (const w of R.walls) { run(w, R.wall, 0.22, wm); run(w, 0.07, 0.24, tm, R.wall); } // 半透明の壁と、上のふち
  for (const d of R.doors || []) run(d, 0.05, 0.3, dm, 0.05);
  for (const [x, y, w, d, h, c, top, rot] of R.items) { box(x, y, w, d, h, M(c), 0.04, rot); if (top) box(x, y, w * 0.94, d * 0.86, 0.06, M(top), h + 0.04, rot); }
  return g;
}
