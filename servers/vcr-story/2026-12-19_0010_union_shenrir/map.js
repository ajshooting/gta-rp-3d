// この場面で使う地図（maps/ の中の物を選ぶ）
import { MASK as M } from '../../../maps/los-santos/mapmask.js';     // 海・道路・建物などの区分
export { TERRAIN } from '../../../maps/los-santos/terrain.js';   // 地面の高さ
import { ROOFS as R } from '../../../maps/los-santos/roofs.js';       // 屋根の高さ
import { BLOCKS as B } from '../../../maps/los-santos/blocks.js';     // 建物の形（壁がまっすぐな柱）
export { UNDER } from '../../../maps/union-underground/undermesh.js'; // ユニオン銀行の地下
// この場面の位置は、地図の縮尺を直す前の係数で測った。見え方が変わらないように、地図のほうをずらして合わせる
const fit = (m) => ({ ...m, X0: m.X0 + 3.1, Y1: m.Y1 - 3.0 });
export const MASK = fit(M), ROOFS = fit(R), BLOCKS = fit(B);
