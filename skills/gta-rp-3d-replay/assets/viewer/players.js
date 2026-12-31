// YouTube / Twitch の埋め込みプレーヤーを同じ操作で扱うための薄いラッパー。
// 埋め込みは localhost か https の通常のWebページで動く（claude.ai のアーティファクト内では外部iframe不可）。

const loaded = {};
function loadScript(src) {
  if (!loaded[src]) {
    loaded[src] = new Promise((res, rej) => {
      const s = document.createElement('script');
      s.src = src; s.async = true;
      s.onload = () => res(); s.onerror = () => rej(new Error('load failed: ' + src));
      document.head.appendChild(s);
    });
  }
  return loaded[src];
}

function ytApi() {
  if (window.YT && window.YT.Player) return Promise.resolve();
  if (!loaded.ytReady) {
    loaded.ytReady = new Promise((res) => {
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => { prev && prev(); res(); };
    });
    loadScript('https://www.youtube.com/iframe_api');
  }
  return loaded.ytReady;
}

export function hms(sec) {
  sec = Math.max(0, Math.floor(sec));
  const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
  return `${h}h${String(m).padStart(2, '0')}m${String(s).padStart(2, '0')}s`;
}

export function vodUrl(vod, sec) {
  sec = Math.max(0, Math.floor(sec));
  if (vod.platform === 'youtube') return `https://www.youtube.com/watch?v=${vod.id}&t=${sec}s`;
  return `https://www.twitch.tv/videos/${vod.id}?t=${hms(sec)}`;
}

let uid = 0;
const SILENT = new URLSearchParams(location.search).has('mute'); // ?mute を付けて開くと、何をしても音を出さない

// 使い終わったプレーヤーは消さずに待避させ、次の人の動画に差し替えて使い回す。
// 音を出している窓（iframe）を消すと、同じサイトのほかの窓の音の出口まで閉じて、全部止まってしまうため（Chromium で確認）。
// 枠の移動は moveBefore（読み込み直しにならない）。使えないブラウザでは、これまでどおり消す
const pool = { youtube: [], twitch: [] }, canMove = 'moveBefore' in Element.prototype;
let park = null;
function parkCore(core) {
  if (!park) { park = document.createElement('div'); park.id = 'vod-park'; park.setAttribute('aria-hidden', 'true'); park.inert = true; document.body.append(park); }
  park.moveBefore(core.frame(), null); pool[core.kind].push(core);
}
// 待避中のプレーヤーを捨てる。ほかに動いている窓がないときだけ呼ぶこと
export function drainPool() { for (const k in pool) { for (const c of pool[k]) { try { c.kind === 'youtube' ? c.p.destroy() : 0; } catch (e) {} } pool[k].length = 0; } if (park) park.innerHTML = ''; }

// 録画が消えた・サブスク限定になった Twitch は、エラーを出さず真っ黒のままになる。見られる動画は1秒ほどで長さが届くので、
// プレーヤーが返事をしているのに（画質の欄が埋まる）GONE_MS のあいだ状態が Idle のまま長さも変わらなければ、見られないとみなす。
// 差し替えた直後は、前の動画の「準備できた」「再生中」が遅れて届く。状態だけで「見られる」と決めず、長さが was（前の動画の長さ）から変わったかで決める
const TW_JS = 'https://player.twitch.tv/js/embed/v1.js', GONE_MS = 6000, wait = (ms) => new Promise((f) => setTimeout(f, ms)), twDur = (p) => { try { return p.getDuration() || 0; } catch (e) { return 0; } };
async function twCheck(p, id, was, stop) { // true 見られる / false 見られない / undefined 決められない / null 返事がない
  for (let idle = 0, odd = 0, mute = 0; ;) {
    await wait(250); if (stop && stop()) return;
    if (document.hidden || !navigator.onLine) continue;
    let s; try { s = p.getPlayerState(); } catch (e) {}
    if (!s || !s.quality || s.videoID !== id) { if ((mute += 250) >= 20000) return null; continue; }
    if (s.duration > 0 && s.duration !== was) return true;
    if (s.playback === 'Idle') { if ((idle += 250) >= GONE_MS) return false; } else if ((odd += 250) >= GONE_MS) return;
  }
}
function newCore(kind, el, owner) {
  const c = { kind, owner, p: null, vid: null, ready: false, frame: () => (kind === 'youtube' ? c.p.getIframe() : el), own: (fn) => (...a) => { if (c.owner) fn(c.owner, ...a); }, onReady: () => { c.ready = true; if (c.owner) c.owner.onReady(); } };
  return c;
}
function startTwitch(core, id, sec) {
  core.vid = id;
  const p = core.p = new Twitch.Player(core.frame().id, { width: '100%', height: '100%', video: 'v' + id, time: hms(sec), parent: [location.hostname], autoplay: false, muted: true, controls: false });
  p.addEventListener(Twitch.Player.READY, core.onReady); p.addEventListener(Twitch.Player.PLAYING, core.own((o) => o.onPlaying()));
}
// 場面の Twitch を、隠した1つのプレーヤーで順に確かめる（再生はしない。見られるなら1本2秒ほど）。終わったプレーヤーは窓で使い回す
export async function probeTwitch(vods, tell) {
  if (!vods.length) return; await loadScript(TW_JS);
  const box = document.createElement('div'), el = document.createElement('div'); box.id = 'vod-probe'; box.setAttribute('aria-hidden', 'true'); box.inert = true;
  el.id = 'vp' + (++uid); el.className = 'vp-inner'; box.append(el); document.body.append(box);
  const core = newCore('twitch', el, null);
  for (const v of vods) {
    if (v.lost) continue; const was = core.p ? twDur(core.p) : 0;
    if (core.p) core.p.setVideo('v' + (core.vid = v.id), 0); else startTwitch(core, v.id, 0);
    const ok = await twCheck(core.p, v.id, was); if (ok === null) break; if (ok !== undefined) tell(v, ok); await wait(800); // 遅れて届く知らせが落ち着いてから次へ
  }
  if (core.p && canMove) { core.ready = true; parkCore(core); } box.remove();
}

export class VodPlayer {
  // paused: true なら、いったん無音で少しだけ再生してから止める（サムネイルや大きな再生ボタンを残さないため）
  constructor(host, vod, startSec, { paused = true, muted = false, volume = 1 } = {}) {
    this.host = host; this.vod = vod; this.yt = vod.platform === 'youtube';
    this.ready = false; this.priming = paused; this.muted = muted; this.volume = volume; this.start = Math.max(0, startSec);
    this.lead = paused && this.yt ? 4.5 : 0; // YouTube は再生を始めて数秒、題名や再生マークを出す。それが消えてから止める
    this.p = null; this.core = null;
    this.init().catch((e) => { console.warn('player', e); this.priming = false; });
  }

  async init() {
    const list = pool[this.vod.platform], k = list.findIndex((c) => c.ready);
    if (k >= 0 && this.host.isConnected) { // 使い回し
      const core = list.splice(k, 1)[0], same = core.vid === this.vod.id, was = this.yt ? 0 : twDur(core.p); core.owner = this; core.vid = this.vod.id; this.core = core; this.p = core.p;
      this.host.moveBefore(core.frame(), null);
      this.ready = true; this.setSound(true); this.ready = false;
      if (this.yt) { this.p.setPlaybackRate(1); this.p.loadVideoById({ videoId: this.vod.id, startSeconds: Math.max(0, this.start - this.lead) }); } else { this.p.setVideo('v' + this.vod.id, this.start); for (const ms of [1200, 3000]) setTimeout(() => { if (!this.dead && !this.strictPlaying()) this.seek(this.start); }, ms); } // Twitch は、差し替えと同時に渡した時刻を無視することがある
      this.fresh = performance.now(); this.onReady(); if (!same) this.watchGone(was); return;
    }
    const el = document.createElement('div'); el.id = 'vp' + (++uid); el.className = 'vp-inner'; this.host.appendChild(el);
    const core = this.core = newCore(this.vod.platform, el, this), { own } = core;
    if (this.yt) {
      await ytApi(); if (this.dead) return;
      this.p = core.p = new YT.Player(el.id, {
        width: '100%', height: '100%', videoId: this.vod.id,
        // controls:0 操作バーなし / iv_load_policy:3 動画内の案内なし / fs:0 全画面ボタンなし
        playerVars: { start: Math.max(0, Math.floor(this.start - this.lead)), autoplay: 0, mute: 1, playsinline: 1, rel: 0, controls: 0, disablekb: 1, fs: 0, iv_load_policy: 3 },
        events: { onReady: core.onReady, onStateChange: own((o, e) => { if (e.data === 1) o.onPlaying(); }), onError: own((o, e) => o.onError(e.data)), onApiChange: own((o) => o.noCaptions()) },
      });
    } else {
      await loadScript(TW_JS); if (this.dead) return;
      startTwitch(core, this.vod.id, this.start); this.p = core.p; this.watchGone(0);
    }
  }
  onReady() {
    if (this.ready) return; this.ready = true;
    if (this.priming) {
      this.setSound(true); this.play();
      setTimeout(() => { if (this.priming) this.primed(); }, 9000 + this.lead * 1000); // 広告などで始まらないときは、待つのをやめる
    } else this.setSound();
  }
  onPlaying() {
    this.noCaptions(); for (const ms of [600, 2000, 5000]) setTimeout(() => this.noCaptions(), ms); // 字幕の部品は再生が始まってから読み込まれる
    if (this.priming) setTimeout(() => this.primed(), this.lead ? this.lead * 1000 : 350); else this.setSound();
  }
  primed() {
    if (!this.priming || this.ending) return; this.ending = true; this.pause();
    setTimeout(() => { if (this.priming) { this.seek(this.start); this.setSound(); this.priming = false; } }, 400);
  }
  async watchGone(was) {
    const c = this.core; if (this.yt || await twCheck(c.p, this.vod.id, was, () => this.dead) !== false || this.dead) return;
    c.ready = true; this.onError('gone'); // 動画が無いだけでプレーヤーは動いているので、次の人に使い回せる
  }
  release() { if (!this.priming) return; this.priming = false; this.setSound(); } // 準備の途中で再生が押された
  onError(code) { this.priming = false; this.failed = code; if (this.onFail) this.onFail(code); }
  noCaptions() {
    if (!this.p) return;
    try { if (this.yt) { this.p.setOption('captions', 'track', {}); this.p.unloadModule('captions'); } else this.p.disableCaptions(); } catch (e) {}
  }
  // 音量は 0〜1（窓は最大、名前の上の配信は 0.5 から）。hush は準備中だけの消音
  setSound(hush = false) {
    if (!this.ready) return;
    const m = hush || this.muted || SILENT;
    try { if (this.yt) { m ? this.p.mute() : this.p.unMute(); this.p.setVolume(Math.round(this.volume * 100)); } else if (m) { this.p.setVolume(0); this.p.setMuted(true); } else { this.p.setMuted(false); this.p.setVolume(this.volume); } } catch (e) {} // Twitch は消音だけだと足りない（下の keepQuiet）
  }
  // Twitch は、再生が始まって約0.35秒後に自分で消音を外す。動画を差し替えたときは、音量も元に戻す。だから先に音量を0にしておき、外れるたびに消音し直す
  keepQuiet(now) {
    if (this.yt || !(this.muted || SILENT) || now - (this.quietAt || 0) < 120) return;
    try { if (this.p.getMuted() === false) { this.quietAt = now; this.setSound(); } } catch (e) {}
  }
  setMuted(m) { this.muted = m; if (!this.priming) this.setSound(); }

  setRate(r) { if (!this.yt || !this.ready || (this.rate || 1) === r) return; this.rate = r; try { this.p.setPlaybackRate(r); } catch (e) {} }
  setVolume(v) { this.volume = v; if (!this.priming) this.setSound(); }

  time() {
    if (!this.ready) return null; this.keepQuiet(performance.now());
    try { const v = this.p.getCurrentTime(); if (this.fresh) {
      const now = performance.now(), age = now - this.fresh;
      if (Math.abs(v - this.start) > 60 && age < 15000) { // まだ前の動画か、Twitch が時刻を無視して別の所から始めた
        if (!this.yt && age > 500 && now - (this.fixAt || 0) > 1500) { this.fixAt = now; this.seek(this.start + age / 1000 + 1); } return null;
      } this.fresh = 0;
    } return v; } catch (e) { return null; }
  }
  // Twitch の isPaused() は、頭出しの後に止まっていても false のことがある。中の状態（Playing / Buffering / Idle / Ready …）で見分ける
  twState() { try { return this.p.getPlayerState().playback || ''; } catch (e) { return ''; } }
  playing() { // 読み込み待ちも含む
    if (!this.ready) return false;
    try { if (this.yt) { const st = this.p.getPlayerState(); return st === 1 || st === 3; } const tw = this.twState(); return tw ? tw === 'Playing' || tw === 'Buffering' : !this.p.isPaused(); } catch (e) { return false; }
  }
  strictPlaying() {
    if (!this.ready) return false;
    try { if (this.yt) return this.p.getPlayerState() === 1; const tw = this.twState(); return tw ? tw === 'Playing' : !this.p.isPaused(); } catch (e) { return false; }
  }
  seek(sec) { if (this.ready) try { this.yt ? this.p.seekTo(Math.max(0, sec), true) : this.p.seek(Math.max(0, sec)); } catch (e) {} }
  play() { if (this.loud()) return; if (this.ready) try { this.yt ? this.p.playVideo() : this.p.play(); } catch (e) {} }
  loud() { // 消音のはずなのに、差し替え直後でまだ音が出る状態か。その間は再生を始めない（少し後に、同期の処理がもう一度呼ぶ）
    if (this.yt || !this.fresh || !(this.muted || SILENT)) return false; const now = performance.now(), age = now - this.fresh;
    try { if (age < 1200 || (age < 6000 && !this.p.getMuted() && this.p.getVolume() > 0)) { this.keepQuiet(now); return true; } } catch (e) {} return false;
  }
  pause() { if (this.ready) try { this.yt ? this.p.pauseVideo() : this.p.pause(); } catch (e) {} }
  destroy() {
    const c = this.core, was = this.ready; this.dead = true; this.priming = false; this.ready = false; this.core = null;
    if (c) c.owner = null;
    if (c && c.p && canMove && this.host.isConnected) {
      try { if (this.yt) { if (was) { c.p.mute(); c.p.stopVideo(); } } else if (was) { c.p.setMuted(true); c.p.pause(); } parkCore(c); } catch (e) {}
    } else if (c && c.p) try { if (this.yt) c.p.destroy(); } catch (e) {}
    this.p = null; this.host.innerHTML = '';
  }
}
