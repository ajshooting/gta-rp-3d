# VCR STORY メイズ銀行強盗 3D再現

2026/12/25 0:19〜0:45（JST、DAY10 の深夜）に、紫ギャング（Paulownia Crane）がメイズ銀行を襲った場面を、関係者の配信から読み取った位置・高度・生死で3D再現したものです。紫ギャング15人（同じ無線で動いた仲間4人を含む）、警察25人を表示しています。

## 開き方

リポジトリのいちばん上のフォルダでサーバーを起動して、http://localhost:8790/viewer/?scene=vcr-story/2026-12-25_0011_maze_paulownia-crane を開きます（選ぶ画面からも開けます）。

```bash
python3 -m http.server 8790 --bind 127.0.0.1
```

使い方は [MANUAL.md](../../../MANUAL.md) にあります。

## この場面だけのこと

- 銀行の中は、1階（ロビー・金庫・廊下）と、一段低い車庫の2つに分かれている。「銀行の中」「金庫」「車庫」の視点で見える。部屋の並びは、配信の画面と中にいた人の位置から起こした自作で、細かい寸法は推定
- 紫の車4台は、初めから車庫に置いてある（実際に入るのは 0:20 ごろ）
- 警察の入口は3つ。西の車庫、東の通用口、正面。北側にもシャッターがあるが、閉じたまま
- 屋上の「16」「14」「71」は、紫ギャングの無線での呼び方（番地から）
- 倒れた警察官は、時間がたつと病院の前へ移される。その所は、位置が一気に変わる
- 始まりは夜、0:22 ごろから明るくなり、0:24 には昼になる（配信の空に合わせた）
- 寧々丸さんは、本人の公開の切り抜きから測った（映っていない間は推定）
- 本人の配信が見られない4人（梟雄しろやさん・Pepperさん・ギルくん・Recapさん）は、ほかの人の画面に映った姿と、約12秒おきの粗い位置の記録から置いた。粗い記録は、銀行の中と車庫を区別できない

## ファイル

| ファイル | 中身 |
| --- | --- |
| `data.js` | 人物、出来事、生死、カメラ、場所の名前、説明文 |
| `map.js` | 使う地図（北の刑務所までの地面・街の建物・銀行の中） |
| `tracks.js` | 測定から自動生成した経路（手で編集しない） |
| `plan.js` | 「おまかせ」の切り替え表と、視点の行き先（手で編集しない） |
| `build/` | `screens.json`＝画面のどこに何があるか、`spec.py`＝人ごとの指定、`measured/`＝測定結果 |

銀行の中の形は、[maps/maze-vcr/room.js](../../../maps/maze-vcr/room.js) にあります。

## 作り直し方

リポジトリのいちばん上のフォルダで動かします。位置を直すときは `build/spec.py` を書き換えてから、上から順に動かします。

```bash
uv run skills/gta-rp-3d-replay/scripts/solve_tracks.py servers/vcr-story/2026-12-25_0011_maze_paulownia-crane
```

```bash
node skills/gta-rp-3d-replay/scripts/director.mjs servers/vcr-story/2026-12-25_0011_maze_paulownia-crane
```

```bash
node skills/gta-rp-3d-replay/scripts/check_data.mjs servers/vcr-story/2026-12-25_0011_maze_paulownia-crane/data.js
```

`measured/s0831.alt.json` と `measured/s0755.alt.json` は、数字で出る高度計を文字認識で読んだ物です。`auto.py go` では作り直せません。

位置の根拠と、推定のままの所は [research-notes.md](research-notes.md) にあります。

## 権利について

地図の区分・地面の高さ・建物の形は、Rockstar Games の GTA5 のデータを参考にしています。権利は Rockstar Games にあります。地図の画像は入れていません。非公式のファンによる再現です。
