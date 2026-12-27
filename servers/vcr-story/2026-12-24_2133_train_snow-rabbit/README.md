# VCR STORY 貨物列車強盗 3D再現

2026/12/24 21:33〜21:54（JST、DAY10）に、桃ギャング（Snow Rabbit）が北の鉄橋で貨物列車を爆破し、金塊を奪った場面を、関係者の配信から読み取った位置・高度・生死で3D再現したものです。桃ギャング15人（加勢を含む）、警察22人を表示しています。

## 開き方

リポジトリのいちばん上のフォルダでサーバーを起動して、http://localhost:8790/viewer/?scene=vcr-story/2026-12-24_2133_train_snow-rabbit を開きます（選ぶ画面からも開けます）。

```bash
python3 -m http.server 8790 --bind 127.0.0.1
```

使い方は [MANUAL.md](../../../MANUAL.md) にあります。

## この場面だけのこと

- 舞台は街の北の鉄橋。地面は、街から北の端まで島全体が入っている（建物の形があるのは街だけ）
- 列車は 21:35:57 ごろ爆破される。貨車は橋の東側から次々に落ち、2両が南岸と北岸に、残りが川に落ちる
- 鉄橋・列車・爆発の煙は自作の形。車両の数・並び・落ちた場所は、画面を見て決めたおおよそ
- 警察は、署の部屋を使って、本署・サンディの署・パレトの署のあいだを一瞬で移る。その所は、位置が一気に変わる。刑務所と病院へ移る所も同じ
- 始まりは昼の明るさで、21:37 から暗くなり、21:42 に夜になる（配信の空に合わせた。街灯の無い山なので、真っ暗にはしていない）
- 本人の配信が見られない2人（ギルくんさん・Pepperさん）は、約12秒おきの粗い位置の記録だけで置いた

## ファイル

| ファイル | 中身 |
| --- | --- |
| `data.js` | 人物、出来事、生死、カメラ、列車、場所の名前、説明文 |
| `map.js` | 使う地図（島全体の地面・街の建物） |
| `decks.js` | 鉄橋の路面。経路を作るときと、ビューアの両方で使う |
| `tracks.js` | 測定から自動生成した経路（手で編集しない） |
| `plan.js` | 「おまかせ」の切り替え表と、視点の行き先（手で編集しない） |
| `build/` | `screens.json`＝画面のどこに何があるか、`spec.py`＝人ごとの指定、`measured/`＝測定結果 |

## 作り直し方

リポジトリのいちばん上のフォルダで動かします。位置を直すときは `build/spec.py` を書き換えてから、上から順に動かします。

```bash
uv run skills/gta-rp-3d-replay/scripts/solve_tracks.py servers/vcr-story/2026-12-24_2133_train_snow-rabbit
```

```bash
node skills/gta-rp-3d-replay/scripts/director.mjs servers/vcr-story/2026-12-24_2133_train_snow-rabbit
```

```bash
node skills/gta-rp-3d-replay/scripts/check_data.mjs servers/vcr-story/2026-12-24_2133_train_snow-rabbit/data.js
```

`solve_tracks.py` は、`build/auto.json` と `build/auto/` のヘリの高度の記録も読みます（公開の対象外）。無いときは `auto.py` で測り直します。

位置の根拠と、推定のままの所は [research-notes.md](research-notes.md) にあります。

## 権利について

地図の区分・地面の高さ・建物の形は、Rockstar Games の GTA5 のデータを参考にしています。権利は Rockstar Games にあります。地図の画像は入れていません。非公式のファンによる再現です。
