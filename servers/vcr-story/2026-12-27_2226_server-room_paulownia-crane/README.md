# VCR STORY サーバールーム強盗 3D再現

2026/12/27 22:20〜23:01（JST、DAY13）に、紫ギャング（Paulownia Crane）が N.O.O.S.E の施設に入り、地下のサーバールームから金を持ち出した場面を、関係者の配信から読み取った位置・高度・生死で3D再現したものです。紫ギャング15人（同じ無線で動いた仲間5人を含む）、警察22人を表示しています。

## 開き方

リポジトリのいちばん上のフォルダでサーバーを起動して、http://localhost:8790/viewer/?scene=vcr-story/2026-12-27_2226_server-room_paulownia-crane を開きます（選ぶ画面からも開けます）。

```bash
python3 -m http.server 8790 --bind 127.0.0.1
```

使い方は [MANUAL.md](../../../MANUAL.md) にあります。

## この場面だけのこと

- 施設の中は、サーバー室・地下の白い通路・地下駐車場・1階・上の階・屋上の6つに分かれる。人が中にいる間は、建物が透けて見える
- 部屋の並びは、中にいた人の画面と、測れた位置の集まりから起こした自作の形。壁の細かい場所と寸法は推定
- 「サーバー室」「地下駐車場」「1階の白い廊下」「屋上」の視点で、それぞれの階の近くから見られる
- 紫のヘリは2機。しろまんたさんの機体は、最後に正面の駐車場に降りて動かなくなる。なるせさんの機体が、marunnnさんを乗せて逃げる
- 22:35〜22:39 は、しろまんたさんとまいたけさんが、施設から約2km北の風力発電所にいる。「風力発電所」の視点で見える
- 始まりは昼。22:25〜22:30 に暗くなり、22:46 ごろ明るくなる（配信の空に合わせた）
- 倒れた警察官は、時間がたつと病院の前へ移される。刑務所へ送られる所も、位置が一気に変わる
- 本人の画面を見られない3人（寧々丸さん・くろのんさん・ごっちゃん@マイキーさん）は、ほかの人の画面と、約12秒おきの粗い位置の記録から置いた。分からない間は、うすく表示する

## ファイル

| ファイル | 中身 |
| --- | --- |
| `data.js` | 人物、出来事、生死、カメラ、場所の名前、説明文 |
| `map.js` | 使う地図（北の刑務所までの地面・街の建物・施設の中） |
| `tracks.js` | 測定から自動生成した経路（手で編集しない） |
| `plan.js` | 「おまかせ」の切り替え表と、視点の行き先（手で編集しない） |
| `build/` | `screens.json`＝画面のどこに何があるか、`spec.py`＝人ごとの指定、`measured/`＝測定結果 |

施設の中の形は [maps/server-vcr/room.js](../../../maps/server-vcr/room.js) です。同じ施設を使う別の場面でも使えます。

## 作り直し方

リポジトリのいちばん上のフォルダで動かします。位置を直すときは `build/spec.py` を書き換えてから、上から順に動かします。

```bash
uv run skills/gta-rp-3d-replay/scripts/solve_tracks.py servers/vcr-story/2026-12-27_2226_server-room_paulownia-crane
```

```bash
node skills/gta-rp-3d-replay/scripts/director.mjs servers/vcr-story/2026-12-27_2226_server-room_paulownia-crane
```

```bash
node skills/gta-rp-3d-replay/scripts/check_data.mjs servers/vcr-story/2026-12-27_2226_server-room_paulownia-crane/data.js
```

位置の根拠と、推定のままの所は [research-notes.md](research-notes.md) にあります。

## 権利について

地図の区分・地面の高さ・建物の外側の形は、Rockstar Games の GTA5 のデータを参考にしています。権利は Rockstar Games にあります。地図の画像は入れていません。非公式のファンによる再現です。
