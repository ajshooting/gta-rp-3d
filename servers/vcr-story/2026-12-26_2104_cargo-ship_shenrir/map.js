// この場面で使う地図（maps/ の中の物を選ぶ）。港（y=-2370）から北のグレープシード（y=4900）と刑務所まで広がるので、地面と区分は地図の全体を使う
export { MASK } from '../../../maps/san-andreas/mapmask.js';       // 海・道路・建物などの区分
export { TERRAIN } from '../../../maps/san-andreas/terrain.js';    // 地面の高さ
export { BLOCKS } from '../../../maps/los-santos/blocks.js';       // 街の建物の形（壁がまっすぐな柱）。港のまわりは blocks.py add で細かくした
export { DETAIL } from '../../../maps/flat/detail.js';               // 街の中の細かい区分（2m）。港の道と線路がはっきり出る
