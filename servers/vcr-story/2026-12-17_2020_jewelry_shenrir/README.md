# VCR STORY 宝石店強盗 3D再現

2026/12/17 20:23:30〜20:40:40（JST、DAY5）に、赤ギャング（SHENRIR）が成功させた宝石店強盗を、関係者の配信と公開の切り抜きから読み取った位置・高度・生死で3D再現したものです。赤ギャング13人と警察19人を表示しています。

## 開き方

リポジトリのいちばん上のフォルダでサーバーを起動して、http://localhost:8790/viewer/?scene=vcr-story/2026-12-17_2020_jewelry_shenrir を開きます（選ぶ画面からも開けます）。

```bash
python3 -m http.server 8790 --bind 127.0.0.1
```

使い方は [MANUAL.md](../../../MANUAL.md) にあります。

## この場面だけのこと

- 「店の中」の視点と、「表示」の「店内を見る」で、建物を透かして店内を見られる
- 店内はこのサーバー独自の作りなので、映った壁・家具と、中にいた人の位置から自作した
- Middleeeさんとギルくんは、本人の配信が見られないので、公開の切り抜き・編集動画から測った。配信の窓では並べられず、一覧の「近い場面を動画で開く」で見る
- Mondoさんとごっちゃんは、見られる映像が無い。粗い位置の記録と、ほかの人の画面から置いた（確かさは「低」）
- 場所の名前（塔・南の屋上など）は、こちらで付けたもの

## ファイル

| ファイル | 中身 |
| --- | --- |
| `data.js` | 人物、出来事、生死、カメラ、説明文 |
| `map.js` | 使う地図（街・建物・店内） |
| `tracks.js` | 測定から自動生成した経路（手で編集しない） |
| `plan.js` | 「おまかせ」の切り替え表と、視点の行き先（手で編集しない） |
| `build/` | `spec.py`＝人ごとの指定、`measured/`＝測定結果 |

## 作り直し方

リポジトリのいちばん上のフォルダで動かします。位置を直すときは `build/spec.py` を書き換えてから、上から順に動かします。

```bash
uv run skills/gta-rp-3d-replay/scripts/solve_tracks.py servers/vcr-story/2026-12-17_2020_jewelry_shenrir
```

```bash
node skills/gta-rp-3d-replay/scripts/director.mjs servers/vcr-story/2026-12-17_2020_jewelry_shenrir
```

```bash
node skills/gta-rp-3d-replay/scripts/check_data.mjs servers/vcr-story/2026-12-17_2020_jewelry_shenrir/data.js
```

位置の根拠と、推定のままの所は [research-notes.md](research-notes.md) にあります。

## 権利について

地図の区分・地面と屋根の高さ・建物の形は、Rockstar Games の GTA5 のデータを参考にしています。権利は Rockstar Games にあります。地図の画像は入れていません。非公式のファンによる再現です。
