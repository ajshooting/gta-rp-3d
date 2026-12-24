# VCR STORY 飛行場強盗 3D再現

2026/12/19 1:47:30〜2:04:30（JST、DAY6）に、桃ギャング（Snow Rabbit）が成功させた飛行場強盗を、関係者の配信から読み取った位置・高度・生死で3D再現したものです。桃ギャング12人と警察17人を表示しています。

## 開き方

リポジトリのいちばん上のフォルダでサーバーを起動して、http://localhost:8790/viewer/?scene=vcr-story/2026-12-19_0150_airport_snow-rabbit を開きます（選ぶ画面からも開けます）。

```bash
python3 -m http.server 8790 --bind 127.0.0.1
```

使い方は [MANUAL.md](../../../MANUAL.md) にあります。

## この場面だけのこと

- 貨物機は自作の形で、胴体の上半分を透かしてある。「貨物機の中」の視点で、操縦席と貨物室にいる3人が見える
- 地面と区分は、北の山まで広げた地図（`maps/los-santos-north`）を使う。北の山に建物の形は無い
- 始まりは夜、1:57 ごろから明るくなり、2:01 には昼になる（配信の空に合わせた）
- Pepperさんとごっちゃん＠マイキーさんは、見られる配信が無い。粗い位置の記録と、ほかの人の画面から置いた
- 月島ごうさんは、画面に地図が出ていない。同じ動きをした人の測定と景色から置いた
- 拠点の部屋の中は作っていない
- 場所の名前は、拠点の「9080」のほかは、こちらで付けたもの

## ファイル

| ファイル | 中身 |
| --- | --- |
| `data.js` | 人物、出来事、生死、カメラ、貨物機、説明文 |
| `map.js` | 使う地図（北の山までの地面・街の建物） |
| `tracks.js` | 測定から自動生成した経路（手で編集しない） |
| `plan.js` | 「おまかせ」の切り替え表と、視点の行き先（手で編集しない） |
| `build/` | `screens.json`＝画面のどこに何があるか、`spec.py`＝人ごとの指定、`measured/`＝測定結果、`review.md`＝機械が決められなかった所 |

## 作り直し方

リポジトリのいちばん上のフォルダで動かします。位置を直すときは `build/spec.py` を書き換えてから、上から順に動かします。

```bash
uv run skills/gta-rp-3d-replay/scripts/solve_tracks.py servers/vcr-story/2026-12-19_0150_airport_snow-rabbit
```

```bash
node skills/gta-rp-3d-replay/scripts/director.mjs servers/vcr-story/2026-12-19_0150_airport_snow-rabbit
```

```bash
node skills/gta-rp-3d-replay/scripts/check_data.mjs servers/vcr-story/2026-12-19_0150_airport_snow-rabbit/data.js
```

`measured/s1381.json`（リモーネ先生）は、狭い範囲の照合を手で足してあります。`auto.py go` をもう一度動かすと上書きされるので、先に控えを取ります。

位置の根拠と、推定のままの所は [research-notes.md](research-notes.md) にあります。

## 権利について

地図の区分・地面の高さ・建物の形は、Rockstar Games の GTA5 のデータを参考にしています。権利は Rockstar Games にあります。地図の画像は入れていません。非公式のファンによる再現です。
