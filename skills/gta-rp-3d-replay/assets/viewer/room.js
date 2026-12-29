// 店内など、地上の建物の中を見せる（map.js の ROOM）。建物は円の中だけ透かし、床・低い壁・家具を置く
import * as THREE from 'three';

// 部屋の座標（建物の向きにそろえた m）→ ゲームの座標
export const roomToWorld = (R, x, y) => { const a = R.rot * Math.PI / 180, c = Math.cos(a), s = Math.sin(a); return [R.x + c * x - s * y, R.y + s * x + c * y]; };
export const roomHole = (R) => { const [x, y] = roomToWorld(R, R.cut.x, R.cut.y); return { x, y, r: R.cut.r, room: true, pit: R.cut.pit && { x: (R.cut.pit[0] + R.cut.pit[2]) / 2, y: (R.cut.pit[1] + R.cut.pit[3]) / 2, w: (R.cut.pit[2] - R.cut.pit[0]) / 2, h: (R.cut.pit[3] - R.cut.pit[1]) / 2 } }; }; // pit：地下がある店で、地面をうすくする四角（店の座標 [x0, y0, x1, y1]）

// 階：1階だけの店は、ROOM にそのまま書く。いくつもあるときは floors（z は ROOM.z からの高さ）に分け、stairs（階段の道筋 [x, y, 高さ]）でつなぐ
export const roomFloors = (R) => R.floors ? R.floors.map((f) => ({ walls: [], items: [], doors: [], labels: [], ...f, wall: f.wall ?? R.wall })) : [{ ...R, id: '', z: 0 }];

// 建物の中にいるか（どれかの階の床の上か、階段の途中）。pad は、床の端からどれだけ外まで中とみなすか（m）
export function inRoom(R, p, pad = 0) {
  const a = R.rot * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), dx = p.x - R.x, dy = p.y - R.y, x = c * dx + s * dy, y = c * dy - s * dx, z = p.z - R.z;
  const off = ([x0, y0], [x1, y1]) => { const u = Math.min(1, Math.max(0, ((x - x0) * (x1 - x0) + (y - y0) * (y1 - y0)) / ((x1 - x0) ** 2 + (y1 - y0) ** 2 || 1))); return [Math.hypot(x0 + (x1 - x0) * u - x, y0 + (y1 - y0) * u - y), u]; };
  const over = (P) => { let q = false; for (let i = 0, j = P.length - 1; i < P.length; j = i++) if (P[i][1] > y !== P[j][1] > y && x < (P[j][0] - P[i][0]) * (y - P[i][1]) / (P[j][1] - P[i][1]) + P[i][0]) q = !q; return q || (pad > 0 && P.some((v, i) => off(P[i ? i - 1 : P.length - 1], v)[0] < pad)); };
  return roomFloors(R).some((f) => z > f.z - 1.5 && z < f.z + 3 && f.areas.some((q) => over(q.pts)))
    || (R.stairs || []).some((q) => q.pts.some((v, i) => { if (!i) return false; const w = q.pts[i - 1], [d, u] = off(w, v); return d < (q.w || 1.5) / 2 + 0.5 + pad && Math.abs(w[2] + (v[2] - w[2]) * u - z) < 2; }));
}

export function buildRoom(R, V, ground) {
  const g = new THREE.Group(); g.position.copy(V(R.x, R.y, R.z)); g.rotation.y = R.rot * Math.PI / 180;
  const mats = new Map(), M = (c, o = 1) => { const k = c + '|' + o; if (!mats.has(k)) mats.set(k, new THREE.MeshStandardMaterial({ color: c, roughness: 0.85, emissive: c, emissiveIntensity: 0.32, side: THREE.DoubleSide, transparent: o < 1, opacity: o, depthWrite: o === 1 })); return mats.get(k); }; // 夜でも見えるように、少し自分で光らせる
  const wm = new THREE.MeshBasicMaterial({ color: 0xd8d2c4, transparent: true, opacity: 0.34, depthWrite: false }), tm = new THREE.MeshBasicMaterial({ color: 0xf2ede0 }), dm = new THREE.MeshBasicMaterial({ color: 0xf0c850 });
  const low = Math.min(...roomFloors(R).map((f) => f.z));
  for (const F of roomFloors(R)) {
    const see = F.z > low ? 0.5 : 1; // 下の階がある床は、透かして下が見えるようにする
    const box = (x, y, w, d, h, mat, z = 0, rot = 0) => { const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat); m.position.set(x, F.z + z + h / 2, -y); m.rotation.y = rot * Math.PI / 180; m.userData.z = F.z; g.add(m); return m; };
    for (const a of F.areas) {
      const m = new THREE.Mesh(new THREE.ShapeGeometry(new THREE.Shape(a.pts.map(([x, y]) => new THREE.Vector2(x, y)))).rotateX(-Math.PI / 2), M(a.color, see)); m.position.y = F.z + 0.04 + (a.up || 0); m.userData.z = F.z; m.renderOrder = see < 1 ? 1 + F.z / 100 : 0; g.add(m);
    }
    const run = ([x0, y0, x1, y1], h, t, mat, z = 0) => { const m = box((x0 + x1) / 2, (y0 + y1) / 2, Math.hypot(x1 - x0, y1 - y0) + t, t, h, mat, z, Math.atan2(y1 - y0, x1 - x0) * 180 / Math.PI); m.renderOrder = mat.transparent ? 1 : 0; };
    for (const w of F.walls) { const h = w[4] ?? F.wall; run(w, h, 0.22, wm); run(w, 0.07, 0.24, tm, h); } // 半透明の壁と、上のふち。5つ目の数字は、その壁だけの高さ（手すりなど）
    for (const d of F.doors || []) run(d, 0.05, 0.3, dm, 0.05);
    for (const [x, y, w, d, h, c, top, rot] of F.items) { box(x, y, w, d, h, M(c), 0.04, rot); if (top) box(x, y, w * 0.94, d * 0.86, 0.06, M(top), h + 0.04, rot); }
  }
  if (R.cut.pit && ground) { // 地下のまわりの土（うすくした地面の下に、海が見えないようにする）。上のふちは地面の高さにそろえる
    const [x0, y0, x1, y1] = R.cut.pit, c = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]], z0 = low - 0.3, p = [], e = 0.05;
    for (let k = 0; k < 4; k++) for (let n = 0, N = 24; n < N; n++) {
      const [a, b] = [n / N, (n + 1) / N].map((u) => { const x = c[k][0] + (c[k + 1][0] - c[k][0]) * u, y = c[k][1] + (c[k + 1][1] - c[k][1]) * u; return [x, y, ground(...roomToWorld(R, x, y)) - R.z + e]; });
      p.push(a[0], z0, -a[1], b[0], z0, -b[1], b[0], b[2], -b[1], a[0], z0, -a[1], b[0], b[2], -b[1], a[0], a[2], -a[1]);
    }
    p.push(x0, z0, -y0, x1, z0, -y0, x1, z0, -y1, x0, z0, -y0, x1, z0, -y1, x0, z0, -y1);
    g.add(new THREE.Mesh(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(p, 3)), new THREE.MeshBasicMaterial({ color: 0x15130f, side: THREE.DoubleSide })));
  }
  for (const s of (R.stairs || []).filter((q) => !q.hide)) for (let i = 1; i < s.pts.length; i++) { // 階段：道筋に沿った、1段ずつの板（平らな所は踊り場）
    const [x0, y0, z0] = s.pts[i - 1], [x1, y1, z1] = s.pts[i], L = Math.hypot(x1 - x0, y1 - y0), n = Math.max(1, Math.round(Math.abs(z1 - z0) / 0.2)), a = Math.atan2(y1 - y0, x1 - x0);
    for (let k = 0; k < n; k++) { const u = (k + 0.5) / n, m = new THREE.Mesh(new THREE.BoxGeometry(L / n + 0.02, 0.1, s.w || 1.5), M(s.color || 0x8a8478)); m.userData.z = z0 + (z1 - z0) * u; m.position.set(x0 + (x1 - x0) * u, z0 + (z1 - z0) * u, -(y0 + (y1 - y0) * u)); m.rotation.y = a; g.add(m); }
  }
  return g;
}
