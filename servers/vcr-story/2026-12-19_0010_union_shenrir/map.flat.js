// 公開用の地図。map.js の地図（ゲームのデータから作った物）は配れないので、無いときはこちらを使う。平面の地図・真上からの写真の影・測った人の動きから作った簡略版（scripts/flat.py）
export const FLAT = true;
import { MASK as M } from '../../../maps/flat/mask-city.js';     // 海・道路・建物などの区分（6m）
import { DETAIL as D } from '../../../maps/flat/detail.js';     // 街の中の細かい区分（2m）
import { TERRAIN as T } from '../../../maps/flat/ground.js';    // 地面の高さ（おおまか）
import { BLOCKS as B } from '../../../maps/flat/blocks.js';     // 建物の輪郭と、影から計算した高さ
export { UNDER } from '../../../maps/flat/union-underground.js'; // 地下（人が通った所のまわりだけ）
// この場面の位置は、地図の縮尺を直す前の係数で測った。map.js と同じだけ、地図のほうをずらして合わせる
const fit = (m) => ({ ...m, X0: m.X0 + 3.1, Y1: m.Y1 - 3.0 });
export const MASK = fit(M), DETAIL = fit(D), TERRAIN = fit(T), BLOCKS = fit(B);
