# VCR STORY パシフィック銀行強盗 3D再現

2026/12/24 1:38〜2:13（JST、DAY9 の深夜）に、青ギャング（Capella）が成功させたパシフィック銀行強盗を、関係者の配信から読み取った位置・高度・生死で3D再現したものです。青ギャング13人、警察22人、救急隊とほか2人を表示しています。

## 開き方

リポジトリのいちばん上のフォルダでサーバーを起動して、http://localhost:8790/viewer/?scene=vcr-story/2026-12-24_0140_pacific_capella を開きます（選ぶ画面からも開けます）。

```bash
python3 -m http.server 8790 --bind 127.0.0.1
```

使い方は [MANUAL.md](../../../MANUAL.md) にあります。

## この場面だけのこと

- 銀行の中は、地下・1階・中2階・2階の4つに分かれている。「銀行の中」と「地下の金庫」の視点で、上の階と地面を透かして見える。部屋の並びは配信の画面に合わせた自作で、細かい寸法は推定
- 屋上にいる人は、その建物の屋根の高さに乗せてある
- 始まりは夜、1:57 ごろから明るくなり、2:01 には昼になる（配信の空に合わせた）
- 警察は、倒れたあと病院で復帰した人が多い。病院へ移る所は、位置が一気に変わる
- 本人の配信が見られない4人（ANSさん・Pepperさん・ギルくん・Cptさん）は、約12秒おきの粗い位置の記録と、ほかの人の画面から置いた。BobSappAimさんは、本人の公開の切り抜きから測り、映っていない間だけ粗い記録を使った
- 「89」「23」「クラウン」「ガレージ側」「正面」は、無線での呼び方。ほかの場所の名前には、こちらで付けたものもある

## ファイル

| ファイル | 中身 |
| --- | --- |
| `data.js` | 人物、出来事、生死、カメラ、場所の名前、説明文 |
| `map.js` | 使う地図（北の刑務所までの地面・街の建物・銀行の中） |
| `tracks.js` | 測定から自動生成した経路（手で編集しない） |
| `plan.js` | 「おまかせ」の切り替え表と、視点の行き先（手で編集しない） |
| `build/` | `screens.json`＝画面のどこに何があるか、`spec.py`＝人ごとの指定、`measured/`＝測定結果、`review.md`＝機械が決められなかった所 |

銀行の中の形は、[maps/pacific-vcr/room.js](../../../maps/pacific-vcr/room.js) にあります。

## 作り直し方

リポジトリのいちばん上のフォルダで動かします。位置を直すときは `build/spec.py` を書き換えてから、上から順に動かします。

```bash
uv run skills/gta-rp-3d-replay/scripts/solve_tracks.py servers/vcr-story/2026-12-24_0140_pacific_capella
```

```bash
node skills/gta-rp-3d-replay/scripts/director.mjs servers/vcr-story/2026-12-24_0140_pacific_capella
```

```bash
node skills/gta-rp-3d-replay/scripts/check_data.mjs servers/vcr-story/2026-12-24_0140_pacific_capella/data.js
```

`measured/s0081.alt.json` は、数字で出る高度計を目で読んだ物です。`auto.py go` では作り直せません。

位置の根拠と、推定のままの所は [research-notes.md](research-notes.md) にあります。

## 権利について

地図の区分・地面の高さ・建物の形は、Rockstar Games の GTA5 のデータを参考にしています。権利は Rockstar Games にあります。地図の画像は入れていません。非公式のファンによる再現です。
