# 地図データ

GTA5 の3Dのデータから作った地図は、権利が Rockstar Games にあり、配ってよいか確認できていないので、リポジトリには入れていません。無いときは、公開用の簡略版（`flat/`）で開きます。

| ファイル | リポジトリに | 作り方 |
| --- | --- | --- |
| `flat/` | ある | 公開用の簡略版の街（`scripts/flat.py`）。平面の地図から写した区分と輪郭、真上からの写真の影から計算した建物の高さ（どちらも画像は入れない）、測った人の動きから作った坂と地下。`roads.js` は、車を道に沿わせるための島全体の道の区分（測るときだけ使い、公開サイトには入らない）。元の地図の権利は Rockstar Games |
| `vangelico-vcr/room.js` | ある | 宝石店の店内。配信の景色と測った位置から起こした自作 |
| `pacific-vcr/room.js` | ある | パシフィック銀行の中。同上 |
| `maze-vcr/room.js` | ある | メイズ銀行の中（1階と、一段低い車庫）。同上 |
| `union-underground/zones.json` | ある | 地下の区画の色分け |
| `los-santos/mapmask.js` | ない | `scripts/make_mask.py`（海・道路・建物などの区分） |
| `los-santos/navgrid.npz` `terrain.js` | ない | 歩ける床のデータから（`scripts/floor.py extract`、`scripts/terrain.py`） |
| `los-santos/roofs.js` | ない | `scripts/roofs.py`（屋根の高さ） |
| `los-santos/blocks.js` | ない | `scripts/blocks.py`（建物の形） |
| `los-santos-north/` | ない | `scripts/terrain.py`、`scripts/make_mask.py`（北の山まで広げた物） |
| `san-andreas/` | ない | 同上（島全体。`terrain.py --fine` で、人が動いた所だけ細かくする） |
| `union-underground/floor.npz` `undermesh.js` | ない | `scripts/floor.py`（地下の床と形） |
| `source/atlas.webp` `source/postals.json` | ない | 位置を測るときの地図画像と番地の一覧。取得元は [sources.md](../../references/sources.md)。測るときだけ使い、3D には要らない |

元のデータの場所と使うときの注意は、[sources.md](../../references/sources.md) の「床のデータ」にあります。元のデータも、`flat/` 以外の作った地図も、自分で見る用にとどめてください。
