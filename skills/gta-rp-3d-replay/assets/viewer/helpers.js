// data.js を書くための道具。1つのキー＝「ある時刻に、だれが、どこで、何をしているか」

export const T = (h, m, s = 0) => h * 3600 + m * 60 + s; // 基準の日の 0時からの秒数。日付をまたぐときは h を 24 以上にする

// 測定した経路（tracks.js）の一部をキーにする道具を作る：const trk = trackKeys(TRACKS)。more で z などを上書き
export const trackKeys = (TRACKS) => (id, t0, t1, mode, more = {}) => TRACKS[id].filter((q) => q[0] >= t0 && q[0] <= t1)
  .map(([t, x, y, z, c, u]) => ({ t, x, y, z, mode, conf: ['高', '中', '低'][c], ...(u ? { tight: true } : {}), ...more })); // u=1 は地下の通路に沿わせた点
// 地図座標で置く。z: null は「その地点の地面」
export const at = (t, x, y, z, more = {}) => ({ t, x, y, z, mode: 'foot', ...more });
// ほかの人の乗り物に同乗・担がれている（位置は相手と同じになる）
export const ride = (t, id, note, more = {}) => ({ t, with: id, mode: 'ride', conf: '中', note, ...more });
// 計器の表示 [秒, 高度m, 方位(北=0・時計回り), km/h] を、近い時刻のキーに付ける（人物カードに出る）
export const withHud = (keys, rows) => {
  for (const [t, alt, hdg, kph] of rows) { let b = null; for (const k of keys) if (!b || Math.abs(k.t - t) < Math.abs(b.t - t)) b = k; if (b && Math.abs(b.t - t) < 3) b.hud = { alt, hdg, kph }; }
  return keys;
};
// 時計の補正をあとから直したとき、その人のキーをまとめてずらす
export const shift = (keys, d) => keys.map((k) => ({ ...k, t: k.t + d }));

// ---- 船の上：船の中心から [船首方向 fw, 左舷 lt（右舷はマイナス）, 高さ z]。GTA のギャラクシー級ヨットの配置
export const DECK = {
  pad: [-31, 0, 12.1],       // 「H」ヘリパッド（船尾寄り）
  bar: [-14, 0, 12.1],       // 日よけの下のバー
  bow: [58, 0, 9.5],         // 船首の先
  fore: [41, 2, 9.5],        // 前甲板（青緑のソファ）
  side: [-4, 8.4, 8.6],      // 左舷の通路
  sideR: [-4, -8.4, 8.6],    // 右舷の通路（客室の扉がある）
  bridge: [19, 0, 12.1],     // 上の段の前方（ガラス張り）
  lounge: [0, 0, 12.1],      // 上の段の船内
  top: [13, 0, 17.5],        // 最上部（マストの前）
  topAft: [-17, 0, 17.5],    // 最上部の後ろ端（ヘリパッドを見下ろす）
  cabin: [-4, -4, 8.6],      // 客室
  hall: [8, -1, 8.6],        // 客室の先の広間（丸窓・赤いじゅうたん）
  foyer: [28, 0, 8.6],       // 前方の広間（黄色い壁・階段。前甲板に出る）
  vault: [-7, 0, 4.3],       // 金庫室（階は推定）
  salon: [-25, 0, 8.6],      // サロン（Hの下の階）
  upper: [-43, 0, 8.6],      // ソファのデッキ
  jacuzzi: [-52, 0, 9.6],    // 丸いジャグジーの中
  rim: [-55.5, 0, 9.7],      // ジャグジーの縁
  stairR: [-55, -6.8, 6.4],  // 船尾の階段（右舷）
  stairL: [-55, 6.8, 6.4],   // 船尾の階段（左舷）
  aft: [-49, 0, 4.3],        // 船尾の部屋
  main: [-57, 0, 4.3],       // 船尾デッキ
  stern: [-59, 0, 4.3],      // 船尾のへり
  platform: [-62, 0, 1.1],   // 海面近くの足場（はしご）
};
export const DECK_LABELS = [
  ['ヘリパッド', 'pad'], ['バー', 'bar'], ['前甲板', 'fore'], ['上の段の前方', 'bridge'], ['最上部', 'top'], ['客室', 'cabin'],
  ['広間（丸窓）', 'hall'], ['前方の広間', 'foyer'], ['金庫室', 'vault'], ['ジャグジー', 'jacuzzi'], ['船尾の部屋', 'aft'], ['船尾デッキ', 'main'],
].map(([name, k]) => ({ name, fw: DECK[k][0], lt: DECK[k][1], z: DECK[k][2] }));
// 船の上に置く。spot は DECK の名前か [fw, lt, z]。d はそこからのずれ
export const yl = (t, spot, more = {}, d = [0, 0, 0]) => {
  const [fw, lt, z] = typeof spot === 'string' ? DECK[spot] : spot;
  return { t, rel: 'YL', fw: fw + d[0], lt: lt + d[1], z: z + d[2], mode: 'foot', ...more };
};

// ---- 「同じ持ち場」の判定。台本（director.mjs）と画面（app.js の固定した窓）で、同じ決まりを使う。
// p, q = { x, y, z, mode, sp 速さ(m/秒), flat 高さが分からないとき true }。返り値は 0（別の場所）〜 1（同じ場所）
const ramp = (d, a, b) => Math.min(1, Math.max(0, (b - d) / (b - a)));
export function samePost(p, q) {
  const d = Math.hypot(p.x - q.x, p.y - q.y, p.flat || q.flat ? 0 : 2 * (p.z - q.z)); // 階が違えば別の場所なので、高さの差は2倍に数える
  if (p.mode === 'heli' || q.mode === 'heli') return ramp(d, 8, 16); // ヘリと地上は別の見え方。同じ機体の2人だけを同じとみる
  return p.sp > 8 && q.sp > 8 ? ramp(d, 45, 90) : ramp(d, 25, 45); // 一緒に走っている車どうしは、少し離れていても同じ
}

// ---- 出来事と「だれがだれを倒したか」（data.js の KILLS）を結びつける。画面と台本（director.mjs）と点検で、同じ決まりを使う。
// e.kills = その出来事で倒れた人の分だけ [{ t, id 倒れた人, by [倒した人…], how 手段, sure 確かなら true }]
// e.fell = その出来事で倒れた人。e.sides = どの陣営の出来事か（ダウンは倒れた側、ほかは出てくる人の陣営）。人の出てこない出来事は、data.js に side: 'police' のように書く。書かなければ、陣営は付かない
export const clock = (s) => { const [h, m, q] = String(s).split(':').map(Number); return h * 3600 + m * 60 + q; }; // '0:53:36' → 秒
export function linkEvents({ EVENTS, ACTORS, TEAMS, KILLS = [] }) {
  const team = new Map(ACTORS.map((a) => [a.id, a.team])), loose = [];
  const near = (id, t) => EVENTS.filter((e) => (e.type === 'down' || e.type === 'attack') && e.actors?.includes(id) && Math.abs(e.t - t) <= 12).sort((p, q) => Math.abs(p.t - t) - Math.abs(q.t - t))[0];
  for (const e of EVENTS) { e.kills = []; e.fell = []; }
  for (const [at, id, by, how = '銃', sure = '推定'] of KILLS) { const t = clock(at), e = near(id, t); if (e) e.kills.push({ t, id, by, how, sure: sure === '確か' }); else loose.push([at, id]); }
  for (const a of ACTORS) a.states.forEach((s, n, S) => { const e = n && s.state !== 'alive' && S[n - 1].state === 'alive' && near(a.id, s.t); if (e && !e.fell.includes(a.id)) e.fell.push(a.id); });
  for (const e of EVENTS) { const T = e.side ? [e.side].flat() : (e.fell.length ? e.fell : e.actors || []).map((id) => team.get(id)); e.sides = TEAMS.map((t) => t[0]).filter((t) => T.includes(t)); }
  return loose;
}
