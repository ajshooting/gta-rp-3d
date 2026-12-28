// 公開用の地図。map.js の地図（ゲームのデータから作った物）は配れないので、無いときはこちらを使う。平面の地図・真上からの写真の影・測った人の動きから作った簡略版（scripts/flat.py）
export const FLAT = true;
export { MASK } from '../../../maps/flat/mask-island.js';      // 海・道路・建物などの区分（6m）
export { DETAIL } from '../../../maps/flat/detail.js';       // 街の中の細かい区分（2m）
export { TERRAIN } from '../../../maps/flat/ground.js';      // 地面の高さ（おおまか）
export { BLOCKS } from '../../../maps/flat/blocks.js';       // 建物の輪郭と、影から計算した高さ
export { ROOM } from '../../../maps/server-vcr/room.js';       // 施設の中（配信の画面を見て作った自作の形）
