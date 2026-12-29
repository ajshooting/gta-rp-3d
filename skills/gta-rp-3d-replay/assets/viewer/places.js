// 使い回せる場所の座標（GTA V のワールド座標。x=東, y=北, z=上, m）

// デルペロ桟橋（GTA の地図に元からある。いつも描く）
export const PIER = {
  line: [{ x: -1592, y: -1036 }, { x: -1700, y: -1124 }, { x: -1808, y: -1201 }],
  end: { x: -1822, y: -1212 },
  ferris: { x: -1663, y: -1126 },
  z: 12.2, // 桟橋の上面（ゲームの床のデータ）
};

// VCR STORY 2026 だけにある海上のドーム島。PLACES に { ...VCR_STORY_2026 } で足す
// 地図画像には無いので、ヘリのミニマップ43枚を、陸だけで位置を合わせて重ね、円を当てはめて形を出した（円の残りのずれ 約1m）
export const VCR_STORY_2026 = {
  domeIsland: { x: -2408, y: -950, r: 139, domeR: 102 },
  garden: { x: -2481, y: -812, r: 99 },
  causeway: [{ x: -2185, y: -380 }, { x: -2268, y: -645 }, { x: -2352, y: -812 }],
  causewayDeck: { x: -2268, y: -645 },
};

// ユニオン銀行の地下。名前は、配信の中での呼び名（VCR STORY 2026 DAY6 の自動字幕と、話した人の位置で確かめた）。
// near: その距離（m）より近づいたときだけ出す
export const UNION_LABELS = [
  { id: 'cross', name: '四つ又', x: 138, y: -599, z: 17, under: true },      // 高速穴と反対側の出口。線路2方向・駅・東トンネルに分かれる
  { id: 'pit', name: '大穴', x: 30, y: -630, z: 14, under: true },           // 金庫室の前の、工事現場の深い穴
  { id: 'exit', name: '高速穴', x: -65, y: -540, z: 31, under: true },       // 高速道路の下の出入口。真上に橋
  { id: 'vault', name: '金庫室', x: 0, y: -680, z: 15, under: true },
  { id: 'slope', name: 'スロープ', x: -20, y: -580, z: 23, under: true, near: 420 },      // 大穴から高速穴へ上る坂
  { id: 'wc', name: 'トイレ・木材', x: 53, y: -771, z: 17, under: true },                 // 東トンネルの奥の、南側の広い所。守りの中心
];

// 配信のミニマップ・計器で確かめた場所（VCR STORY 2026）
export const SPOTS = {
  hospital: { x: -478, y: -1002, z: 30 },        // 病院の入口付近
  missionRow: { x: 440, y: -985, z: 31 },        // ミッションロウ警察署
  church: { x: -1656, y: -277, z: 49 },          // 墓地の横の教会
  mechanicRoof: { x: -101, y: -460, z: 42 },     // メカニックの屋上（ヘリの修理）
  yachtAnchor: { x: -2074, y: -1014, hdg: 288 }, // 客船強盗の客船（停泊。船首方位288°、長さ約121m）
};
