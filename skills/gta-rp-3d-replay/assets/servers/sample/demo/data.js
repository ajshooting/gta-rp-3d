// 場面のデータ。いまの中身は動作確認用の架空の場面なので、全部置き換える。
// 座標は GTA V のワールド座標（x=東, y=北, z=上, m）。時刻 t は基準の日の 0時（JST）からの秒数。
// conf（位置の確からしさ）: 高=測定した / 中=測定した点の間・別の人の画面から / 低=推定
import { T, trackKeys, at, ride, yl, withHud } from '../../../viewer/helpers.js';
import { VCR_STORY_2026, SPOTS } from '../../../viewer/places.js';
import { TRACKS } from './tracks.js';

const trk = trackKeys(TRACKS);

export const SCENE = {
  meta: { crime: '客船', group: '強盗チーム', result: '', date: '2026-01-01', time: '21:00〜21:02' }, // 選ぶ画面に出す内容（犯罪の種類・やった側・結果・日付・時間）
  title: 'サンプルの場面',
  subtitle: '2026/01/01 21:00〜21:02 JST ・ 動作確認用の架空のデータ',
  // sky: [[T(21, 0), 1], [T(21, 1), 0]],              // ゲーム内の空の暗さ 0=昼 1=夜。書くと「昼夜の変化」になる
  start: T(21, 0), end: T(21, 2), focus: T(21, 0, 20), // focus = 開いたときの時刻
  origin: { x: -1500, y: -800 },                       // 3Dの原点。場面の真ん中あたり
};

// [id, 名前, 補足, 色]。id が 'police' の人だけ、警察の車両・ヘリの見た目になる
export const TEAMS = [
  ['gang', '強盗チーム', '無線の一覧から', '#e03232'],
  ['police', '警察', '', '#5db6e5'],
];

// 船。場面に船が無ければ null にする（甲板の座標 yl() と「船内を透かす」は使えなくなる）
export const YACHT = {
  name: '客船', sub: '強盗チームが占拠', length: 121,
  keys: [{ t: T(21, 0), ...SPOTS.yachtAnchor, conf: '高' }, { t: T(21, 2), ...SPOTS.yachtAnchor, conf: '高' }],
};

// ---- 地下のある場面だけで使う。使うときは map.js に UNDER も足す（無ければ null と空のまま）
export const HOLE = null;  // 地表を丸く透かして地下を見せる範囲 { x, y, r: 半径m }
export const PROPS = [];   // 目印の小物 { kind: 'truck' など（app.js の buildProps）, x, y, z, rot: 度 }
export const SKIPS = [];   // 動きの少ない時間の早送り [開始, 終了, 何倍]。例 [T(21, 5), T(21, 9), 12]

// おまかせ（自動切り替え）の手直し。その間、その人を選ばれやすく（w を足す）・されにくく（負の数）する。例 { id: 'a', t0: T(21, 0), t1: T(21, 1), w: 5 }
// 直したら scripts/director.mjs を実行し直す
export const DIRECT = [];

export const PLACES = {
  ...VCR_STORY_2026,
  towers: [],   // 屋上を使う建物 { x, y, z: 屋上の高さ, w, d }
  ground: [],   // 計器などで地面の高さが分かった場所 { x, y, z, r: 効く半径 }
  labels: [     // 地名の札。重なったときは前のものを優先して残す。地下の札には under: true
    { id: 'island', name: 'ドーム島', x: -2391, y: -932, z: 70 },
    { id: 'pier', name: 'デルペロ桟橋', x: -1700, y: -1124, z: 14 },
    { id: 'hospital', name: '病院', x: SPOTS.hospital.x, y: SPOTS.hospital.y, z: 36 },
  ],
};

// カメラの位置のボタン。先頭が、開いたときの画面。ship:true は船の中心からのずれ
export const CAMERAS = [
  { id: 'main', name: '交戦エリア', ship: true, target: [20, 60, 45], from: [300, -330, 230] },
  { id: 'overview', name: '全景', target: [-1350, -760, 0], from: [-900, -2650, 1850] },
];

// mode: heli boat pboat car bike foot diver lying ride wreck gap（gap=位置不明。3Dに出さない）
// state: alive down dead hospital arrested unknown
// キーの印: jump=瞬間移動（病院への搬送など） / hard=なめらかにしない一瞬（激突・墜落） / tight=地下の通路に沿わせた点（build_tracks.py が付ける。角を丸めすぎない）
export const ACTORS = [
  {
    id: 'a', name: 'サンプルA', team: 'gang', color: '#ff7a1a', role: '強盗チーム（ヘリ）',
    vod: null, // { platform: 'youtube' | 'twitch', id, j0: 基準の日の0時が動画の何秒目か, calib: 合わせ方, locked: '見られない理由（あれば）' }
    // 本人の配信がなく、編集された動画しか無いとき: clip: { … }（書き方は references/viewer.md）
    evidence: ['架空のデータ'],
    keys: withHud([
      ...trk('sample_heli', T(21, 0), T(21, 0, 50), 'heli'),
      yl(T(21, 0, 56), 'pad', { mode: 'heli', conf: '高', note: 'ヘリパッドに着陸' }, [0, 0, 2.6]),
      yl(T(21, 2), 'pad', { mode: 'heli', conf: '高' }, [0, 0, 2.6]),
    ], [[T(21, 0, 15), 95, 270, 130]]),
    states: [{ t: T(21, 0), state: 'alive' }],
  },
  {
    id: 'b', name: 'サンプルB', team: 'gang', color: '#ffd84a', role: '強盗チーム',
    vod: null, evidence: ['架空のデータ'],
    keys: [
      yl(T(21, 0), 'fore', { conf: '高' }),
      yl(T(21, 0, 12), 'top', { conf: '高' }),
      yl(T(21, 0, 30), 'topAft', { mode: 'lying', conf: '高', note: '最上部でダウン' }),
      yl(T(21, 1, 0), 'topAft', { mode: 'lying', conf: '高' }),
      ride(T(21, 1, 10), 'a', 'Aのヘリに乗せられる'),
    ],
    states: [{ t: T(21, 0), state: 'alive' }, { t: T(21, 0, 30), state: 'down', note: '最上部でダウン' }],
  },
  {
    id: 'c', name: 'サンプルC', team: 'police', color: '#58a6ff', role: '警察',
    vod: null, evidence: ['架空のデータ'],
    keys: [
      at(T(21, 0), -1640, -1010, null, { mode: 'car', conf: '中' }),
      at(T(21, 0, 25), -1590, -1040, null, { mode: 'car', conf: '中' }),
      at(T(21, 0, 30), -1600, -1042, null, { conf: '中' }),
      at(T(21, 1, 0), -1660, -1092, null, { conf: '低', note: '桟橋を走る（推定）' }),
    ],
    states: [{ t: T(21, 0), state: 'alive' }],
  },
];

// 3Dに位置を出していない関係者 { name, note, vod }
export const ROSTER = [];

// type: down=ダウン shot=発砲 attack=撃墜・墜落 info=動き clip=クリップ。actors の最後の人の位置に印が出る。人がいなければ at: [x, y, z]
export const EVENTS = [
  { t: T(21, 0, 30), type: 'down', title: 'ダウン：サンプルB（最上部）', src: '架空のデータ', actors: ['b'] },
  { t: T(21, 1, 10), type: 'info', title: 'サンプルAがBを回収', actors: ['a'] },
];

// だれがだれを倒したか。[倒れた時刻, 倒れた人, [倒した人（2人以上なら、そのうちのだれか）], 手段, '確か' か '推定']。分からないもの・落下・墜落は書かない
export const KILLS = [
  // ['21:00:30', 'b', ['a'], '銃', '確か'],
];

// 画面の上に出す「いま何が起きているか」
export const PHASES = [
  { t: T(21, 0), text: '強盗チームが客船を占拠' },
  { t: T(21, 0, 56), text: 'ヘリが船に降りて仲間を回収' },
];

// 「このデータについて」の中身（HTML）。時刻の合わせ方・位置の根拠・推定のままの所・地図の出どころを書く
export const ABOUT = `
<p>動作確認用の架空の場面です。</p>
<h3>地図について</h3>
<p>海岸線・道路・建物の区分は GTA V の地図（© Rockstar Games）から抽出し、立体の形は自作の簡易モデルです。</p>`;
