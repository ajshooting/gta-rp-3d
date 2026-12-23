// カメラ操作。「注視点」を持ち続けないので、だれを選んで解除しても、拡大の限界や回転の速さは変わらない。
//   回転：つかんだ場所を中心に回る（追尾中はその人が中心）。1pxあたりの角度は、いつでも同じ
//   拡大：カーソルの場所へ寄る（追尾中はその人へ）。寄れる限界は、その場所からの距離で決まる
//   移動：つかんだ場所の遠さに合わせて動くので、地面を引っぱる感覚になる
import * as THREE from 'three';

const YAW = 0.0048, PITCH = 0.0040;           // 回転の速さ（ラジアン／px）
const MIN = 7, MAX_OUT = 9000;                // 寄れる限界（m）と、離れられる限界（m）
const P_MIN = -0.12, P_MAX = 1.54;            // 見下ろす角度の範囲（ほぼ水平〜ほぼ真上）
const UP = new THREE.Vector3(0, 1, 0);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const wrap = (a) => Math.atan2(Math.sin(a), Math.cos(a));

export class CameraControls {
  // pick(ray): 画面の1点の先にある物の位置（無ければ null）／ground(x, z): その場所の地面の高さ／focus(): 追尾中の人の位置
  constructor(camera, el, { pick, ground, focus, onUser = () => {}, onPan = () => {} }) {
    Object.assign(this, { camera, el, pick, ground, focus, onUser, onPan });
    this.pos = camera.position.clone(); this.yaw = 0; this.pitch = 0.6;   // 目標
    this.cPos = this.pos.clone(); this.cYaw = 0; this.cPitch = 0.6;       // いまの表示（目標を少し遅れて追う）
    this.ptr = new Map(); this.mode = null; this.anim = null; this.pivot = null; this.zoomAt = null;
    this.ray = new THREE.Raycaster();
    el.style.touchAction = 'none';
    el.addEventListener('pointerdown', (e) => this.down(e));
    el.addEventListener('pointermove', (e) => this.move(e));
    for (const n of ['pointerup', 'pointercancel', 'lostpointercapture']) el.addEventListener(n, (e) => this.up(e));
    el.addEventListener('contextmenu', (e) => e.preventDefault());
    el.addEventListener('wheel', (e) => this.wheel(e), { passive: false });
  }

  // ---- 向きの計算
  dir(yaw = this.yaw, pitch = this.pitch) { return new THREE.Vector3(Math.sin(yaw) * Math.cos(pitch), -Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch)); }
  lookAt(pos, target) {
    const d = target.clone().sub(pos); this.pos.copy(pos);
    this.yaw = Math.atan2(d.x, d.z); this.pitch = clamp(Math.atan2(-d.y, Math.hypot(d.x, d.z)), P_MIN, P_MAX);
  }
  snap() { this.anim = null; this.cPos.copy(this.pos); this.cYaw = this.yaw; this.cPitch = this.pitch; }
  // 画面の1点から伸びる線（表示中のカメラではなく目標のカメラで計算し、慣性の途中でもずれないようにする）
  rayAt(x, y) {
    const r = this.el.getBoundingClientRect(), c = this.camera;
    const p = c.position.clone(), q = c.quaternion.clone();
    this.apply(this.pos, this.yaw, this.pitch);
    this.ray.setFromCamera({ x: (x - r.left) / r.width * 2 - 1, y: 1 - (y - r.top) / r.height * 2 }, c);
    const out = this.ray.ray.clone(); c.position.copy(p); c.quaternion.copy(q); c.updateMatrixWorld();
    return out;
  }
  apply(pos, yaw, pitch) { this.camera.position.copy(pos); this.camera.lookAt(pos.clone().add(this.dir(yaw, pitch))); this.camera.updateMatrixWorld(); }
  // 操作の基準にする場所。空や地平線の近くを指したときは、遠すぎる点を使わない（そこを中心に回すと大きく振られるため）
  anchor(x, y) {
    const f = this.focus(); if (f) return f.clone();
    const r = this.el.getBoundingClientRect(), hit = this.pick(this.rayAt(x, y));
    const h = Math.max(4, this.pos.y - this.ground(this.pos.x, this.pos.z)), far = Math.max(120, h * 4);
    if (hit && (hit.solid || hit.point.distanceTo(this.pos) <= far)) return hit.point;
    const mid = this.pick(this.rayAt(r.left + r.width / 2, r.top + r.height / 2));
    if (mid && mid.point.distanceTo(this.pos) <= far) return mid.point;
    return this.pos.clone().addScaledVector(this.dir(), clamp(h * 1.2, 60, 300));
  }
  floor(p) { return Math.max(this.ground(p.x, p.z), 0) + 2; }

  // ---- 3つの動き
  rotate(dx, dy) {
    const P = this.pivot, yaw = -dx * YAW, before = this.pitch;
    this.pos.sub(P).applyAxisAngle(UP, yaw).add(P); this.yaw = wrap(this.yaw + yaw);
    const pitch = clamp(this.pitch + dy * PITCH, P_MIN, P_MAX) - before; if (!pitch) return;
    const right = new THREE.Vector3(-Math.cos(this.yaw), 0, Math.sin(this.yaw));
    for (const f of [1, 0.6, 0.3, 0.12, 0.04]) { // 地面や海にもぐる手前で止める
      const next = this.pos.clone().sub(P).applyAxisAngle(right, -pitch * f).add(P);
      if (next.y < this.floor(next) && next.y < this.pos.y) continue;
      this.pos.copy(next); this.pitch += pitch * f; break;
    }
  }
  pan(dx, dy, x, y) {
    // つかんだ場所が指の下に来るように動かす。線が水平に近くて決められないときだけ、遠さからの概算で動かす
    const A = this.pivot, ray = this.rayAt(x, y), t = ray.direction.y < -0.06 ? (A.y - ray.origin.y) / ray.direction.y : -1;
    if (t > 0 && t < this.panDist * 6) {
      const hit = ray.origin.clone().addScaledVector(ray.direction, t);
      this.pos.x += A.x - hit.x; this.pos.z += A.z - hit.z; this.pos.y = Math.max(this.pos.y, this.floor(this.pos)); return;
    }
    const h = this.el.clientHeight || 1, m = 2 * this.panDist * Math.tan(this.camera.fov * Math.PI / 360) / h;
    const fwd = new THREE.Vector3(Math.sin(this.yaw), 0, Math.cos(this.yaw)), right = new THREE.Vector3(-fwd.z, 0, fwd.x);
    this.pos.addScaledVector(right, -dx * m).addScaledVector(fwd, dy * m / Math.max(0.35, Math.sin(this.pitch)));
    this.pos.y = Math.max(this.pos.y, this.floor(this.pos));
  }
  zoom(factor, A) {
    const v = this.pos.clone().sub(A), d = v.length() || 1; let to = d * factor;
    if (factor < 1) to = Math.max(to, Math.min(d, MIN));
    const next = A.clone().addScaledVector(v, to / d);
    if (factor > 1 && next.length() > MAX_OUT) return;
    next.y = Math.max(next.y, this.floor(next)); this.pos.copy(next);
  }

  // ---- 入力
  user() { this.anim = null; this.onUser(); }
  down(e) {
    if (e.pointerType === 'mouse' && this.ptr.size) return;
    this.ptr.set(e.pointerId, { x: e.clientX, y: e.clientY }); try { this.el.setPointerCapture(e.pointerId); } catch { /* すでに離れた指 */ }
    if (this.anim) { this.pos.copy(this.cPos); this.yaw = this.cYaw; this.pitch = this.cPitch; }
    this.user();
    if (this.ptr.size === 1) {
      this.pivot = this.anchor(e.clientX, e.clientY); this.panDist = this.pivot.distanceTo(this.pos);
      this.mode = e.button === 2 || e.button === 1 || e.shiftKey || e.ctrlKey || e.metaKey ? 'pan' : 'rotate'; this.moved = 0;
    } else this.pinchStart();
  }
  pinchStart() {
    const [a, b] = [...this.ptr.values()]; this.mode = 'pinch';
    this.pin = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, d: Math.hypot(a.x - b.x, a.y - b.y) };
    this.pivot = this.anchor(this.pin.x, this.pin.y); this.panDist = this.pivot.distanceTo(this.pos);
  }
  move(e) {
    const p = this.ptr.get(e.pointerId); if (!p || !this.mode) return;
    const dx = e.clientX - p.x, dy = e.clientY - p.y; p.x = e.clientX; p.y = e.clientY;
    if (this.mode === 'pinch') {
      if (this.ptr.size < 2) return;
      const [a, b] = [...this.ptr.values()], n = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, d: Math.hypot(a.x - b.x, a.y - b.y) };
      if (this.pin.d > 0 && n.d > 0) this.zoom(this.pin.d / n.d, this.focus()?.clone() || this.pivot);
      if (!this.focus()) this.pan(n.x - this.pin.x, n.y - this.pin.y, n.x, n.y);
      this.panDist = this.pivot.distanceTo(this.pos); this.pin = n; return;
    }
    this.moved += Math.abs(dx) + Math.abs(dy); if (this.moved < 4) return; // クリックの手ぶれでは動かさない
    if (this.mode === 'rotate') { const f = this.focus(); if (f) this.pivot.copy(f); this.rotate(dx, dy); } else { this.onPan(); this.pan(dx, dy, e.clientX, e.clientY); }
  }
  up(e) {
    if (!this.ptr.delete(e.pointerId)) return;
    this.mode = null;
    if (this.ptr.size === 1) { const [q] = this.ptr.values(); this.pivot = this.anchor(q.x, q.y); this.panDist = this.pivot.distanceTo(this.pos); this.mode = 'rotate'; this.moved = 0; } // 指を1本離したら、残りの指で回転
  }
  wheel(e) {
    e.preventDefault(); if (this.anim) { this.pos.copy(this.cPos); this.yaw = this.cYaw; this.pitch = this.cPitch; } this.user();
    const px = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1);
    const k = clamp(px * (e.ctrlKey ? 0.01 : 0.0016), -0.35, 0.35), now = performance.now(), z = this.zoomAt;
    // 続けて回している間は、最初に指した場所へ寄り続ける（途中で行き先が変わると、ふらつくため）
    if (!z || now - z.t > 300 || Math.hypot(e.clientX - z.x, e.clientY - z.y) > 12 || this.focus()) this.zoomAt = { x: e.clientX, y: e.clientY, A: this.anchor(e.clientX, e.clientY) };
    this.zoomAt.t = now; this.zoom(Math.exp(k), this.zoomAt.A);
  }

  // ---- 毎コマ
  flyTo(target, from, dur = 0.9) {
    const s = { pos: this.cPos.clone(), yaw: this.cYaw, pitch: this.cPitch }; this.lookAt(from, target);
    const near = s.pos.distanceTo(this.pos) < 0.5; this.anim = near ? null : { s, e: { pos: this.pos.clone(), yaw: this.yaw, pitch: this.pitch }, u: 0, dur };
  }
  shift(d) { // 追尾：相手が動いたぶんだけ、カメラも平行に動かす
    this.pos.add(d); this.cPos.add(d); if (this.anim) { this.anim.s.pos.add(d); this.anim.e.pos.add(d); }
  }
  update(dt) {
    if (this.anim) {
      const a = this.anim; a.u = Math.min(1, a.u + dt / a.dur); const e = a.u < 0.5 ? 2 * a.u * a.u : 1 - Math.pow(-2 * a.u + 2, 2) / 2;
      this.cPos.lerpVectors(a.s.pos, a.e.pos, e); this.cYaw = a.s.yaw + wrap(a.e.yaw - a.s.yaw) * e; this.cPitch = a.s.pitch + (a.e.pitch - a.s.pitch) * e;
      if (a.u >= 1) this.anim = null;
    } else {
      const k = 1 - Math.exp(-dt * 22);
      this.cPos.lerp(this.pos, k); this.cYaw += wrap(this.yaw - this.cYaw) * k; this.cPitch += (this.pitch - this.cPitch) * k;
    }
    this.apply(this.cPos, this.cYaw, this.cPitch);
  }
}
