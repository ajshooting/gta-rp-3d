# VCR STORY エアドロップ争奪戦 3D再現

2026/12/24 22:05〜22:33（JST、DAY10）に、街の南の団地へ落とされた荷物（エアドロップ）を、青ギャング（Capella）・紫ギャング（Paulownia Crane）・桃ギャング（Snow Rabbit）・湯ノ原幕府が取り合った場面を、関係者の配信から読み取った位置・高度・生死で3D再現したものです。青13人、紫11人、桃10人、幕府9人、警察3人、救急隊と見物の7人の、53人を表示しています。

荷物の中身は青のえでんさんが全部取りましたが、倒れたところを幕府が運び出し、最後は桃の叶さんが拠点へ連れて行っています。

## 開き方

リポジトリのいちばん上のフォルダでサーバーを起動して、http://localhost:8790/viewer/?scene=vcr-story/2026-12-24_2206_airdrop_capella を開きます（選ぶ画面からも開けます）。

```bash
python3 -m http.server 8790 --bind 127.0.0.1
```

使い方は [MANUAL.md](../../../MANUAL.md) にあります。

## この場面だけのこと

- 4つの組が、おたがいに敵です。「敵味方の色」を入れると、組ごとの色になります
- 屋上にいる人は、その建物の屋根の高さに乗せてあります。団地の家は、1階の張り出し屋根と2階の屋根の2段です
- 赤い煙の下の木箱が荷物です。画面では 22:14:11 に開いています
- 線路の切り通し（鬼ヶ谷テンさんが倒れた所）は、本当は道より8mほど低い所です。そこから川岸へ抜けるトンネルとあわせて、手元の地面のデータに無いので、道と同じ高さで表しています
- 本人の配信が見られない4人（BobSappAimさん・Pepperさん・寧々丸さん・梟雄しろやさん）は、約12秒おきの粗い位置の記録だけで置きました
- 「スーパー」「9196」「9197」「9183の屋上」は、無線での呼び方です。ほかの場所の名前には、こちらで付けたものもあります

## ファイル

| ファイル | 中身 |
| --- | --- |
| `data.js` | 人物、出来事、生死、カメラ、場所の名前、説明文 |
| `decks.js` | 川と水路に架かる橋（中心線と高さ） |
| `map.js` | 使う地図 |
| `tracks.js` | 測定から自動生成した経路（手で編集しない） |
| `plan.js` | 「おまかせ」の切り替え表と、視点の行き先（手で編集しない） |
| `build/` | `screens.json`＝画面のどこに何があるか、`spec.py`＝人ごとの指定、`measured/`＝測定結果、`review.md`＝機械が最初に決められなかった所 |

## 作り直し方

リポジトリのいちばん上のフォルダで動かします。位置を直すときは `build/spec.py` を書き換えてから、上から順に動かします。

```bash
uv run skills/gta-rp-3d-replay/scripts/solve_tracks.py servers/vcr-story/2026-12-24_2206_airdrop_capella
```

```bash
node skills/gta-rp-3d-replay/scripts/director.mjs servers/vcr-story/2026-12-24_2206_airdrop_capella
```

```bash
node skills/gta-rp-3d-replay/scripts/check_data.mjs servers/vcr-story/2026-12-24_2206_airdrop_capella/data.js
```

位置の根拠と、推定のままの所は [research-notes.md](research-notes.md) にあります。

## 権利について

地図の区分・地面の高さ・建物の形は、Rockstar Games の GTA5 のデータを参考にしています。権利は Rockstar Games にあります。地図の画像は入れていません。非公式のファンによる再現です。
