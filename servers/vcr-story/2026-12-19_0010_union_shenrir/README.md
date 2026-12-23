# VCR STORY ユニオン銀行強盗 3D再現

2026/12/19 0:10〜1:00（JST、DAY6 の夜）に、赤ギャング（SHENRIR）が成功させたユニオン銀行強盗を、関係者の配信アーカイブから読み取った位置・高度・生死で3D再現したビューアです。赤ギャング13人と警察17人を表示しています。ごっちゃんだけは、この場面の公開動画が見つからないため、一覧の下に名前だけ載せています。

## 開き方

リポジトリのいちばん上のフォルダでサーバーを起動して、http://localhost:8790/viewer/?scene=vcr-story/2026-12-19_0010_union_shenrir を開きます（選ぶ画面からも開けます）。

```bash
python3 -m http.server 8790 --bind 127.0.0.1
```

使い方は [MANUAL.md](../../../MANUAL.md) にあります。この場面だけのこと：

- 地名は、みんなが使っていた呼び名（四つ又・大穴・高速穴・スロープなど）。「スロープ」と「地下鉄の駅」は、近づくと出る
- 早送りになる時間：0:10:30〜17:20、0:21:00〜23:50、0:28:40〜32:40、0:34:20〜39:30、0:40:10〜41:30
- MiddleeeさんとMondoさんは、編集された動画しか見られないので、配信の窓では並べられない

## ファイル

| ファイル | 中身 |
| --- | --- |
| `data.js` | 人物、出来事、生死、小物、カメラ、説明文 |
| `map.js` | 使う地図（街・建物・地下） |
| `tracks.js` | 測定から自動生成した経路（手で編集しない） |
| `plan.js` | 「おまかせ」の切り替え表と、視点の行き先（手で編集しない） |
| `build/` | 経路を作り直す道具一式（`spec.py`＝人ごとの指定、`measured/`＝測定結果、`map/`＝床と地表の高さ） |

## 作り直し方

リポジトリのいちばん上のフォルダで動かします。

位置を直すときは `build/spec.py` を書き換えてから、経路を作り直します（全員で約50秒。後ろに人の id を付けると、その人だけ。初めての1回は全員で動かす）。

```bash
uv run --no-project --with numpy,scipy python servers/vcr-story/2026-12-19_0010_union_shenrir/build/build.py
```

位置や出来事を変えたら、おまかせの切り替え表も作り直します。

```bash
node skills/gta-rp-3d-replay/scripts/director.mjs servers/vcr-story/2026-12-19_0010_union_shenrir
```

最後に点検します。

```bash
node skills/gta-rp-3d-replay/scripts/check_data.mjs servers/vcr-story/2026-12-19_0010_union_shenrir/data.js
```

位置の作り方と、推定のままの所は `research-notes.md` にあります。

## 権利について

地図の区分・地表の高さ・建物の形・地下の床の形は、Rockstar Games の GTA5 のデータを参考にしています。権利は Rockstar Games にあります。地図の画像は入れていません。壁・建物・人・車・小物は自作の簡易モデルです。非公式のファンによる再現です。
