// この場面で使う地図（maps/ の中の物を選ぶ）。街の東の施設から北の刑務所（y=2537）まで広がるので、地面と区分は地図の全体を使う
export { MASK } from '../../../maps/san-andreas/mapmask.js';       // 海・道路・建物などの区分
export { TERRAIN } from '../../../maps/san-andreas/terrain.js';    // 地面の高さ
export { BLOCKS } from '../../../maps/los-santos/blocks.js';       // 街の建物の形（壁がまっすぐな柱）。施設の外側も足してある
export { DETAIL } from '../../../maps/flat/detail.js';               // 街の中の細かい区分（2m）
export { ROOM } from '../../../maps/server-vcr/room.js';               // 施設の中（配信の画面を見て作った自作の形）
