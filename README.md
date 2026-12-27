# GTA RP 3D再現

GTA RP の事件を、関係者の配信から位置・高度・生死を測って、時刻どおりに動く3Dにしたものです。サーバーや犯罪の種類を選んで見られます。別のサーバー・別の事件も、同じ形で足せます。

## 見かた

このフォルダでサーバーを起動します。

```bash
python3 -m http.server 8790 --bind 127.0.0.1
```

http://localhost:8790/ を開くと、場面を選ぶ画面が出ます。`index.html` を直接ダブルクリックしても動きません。three.js を CDN から読むので、インターネット接続が要ります。

画面の使い方は [MANUAL.md](MANUAL.md) にあります。

## 入っている場面

| サーバー | 日時 | 事件 | 組織 | 見どころ |
| --- | --- | --- | --- | --- |
| VCR STORY | 2026/12/17 20:23〜20:40 | [宝石店](servers/vcr-story/2026-12-17_2020_jewelry_shenrir/README.md) | 赤ギャング（SHENRIR） | 屋上の見張り、店内への突入、3方向への逃走 |
| VCR STORY | 2026/12/19 0:10〜1:00 | [ユニオン銀行](servers/vcr-story/2026-12-19_0010_union_shenrir/README.md) | 赤ギャング（SHENRIR） | 地下の籠城と脱出 |
| VCR STORY | 2026/12/19 0:17〜0:40 | [客船](servers/vcr-story/2026-12-19_0017_cruise_foxy-tempest/README.md) | 巫神チーム（Foxy Tempest） | ヘリの撃ち合い |
| VCR STORY | 2026/12/19 1:47〜2:04 | [飛行場](servers/vcr-story/2026-12-19_0150_airport_snow-rabbit/README.md) | 桃ギャング（Snow Rabbit） | 貨物機への突入、拠点での籠城、北の山までのヘリの追跡 |
| VCR STORY | 2026/12/24 1:38〜2:13 | [パシフィック銀行](servers/vcr-story/2026-12-24_0140_pacific_capella/README.md) | 青ギャング（Capella） | 地下の金庫、屋上の取り合い、倒れた仲間の奪い返し |
| VCR STORY | 2026/12/24 21:33〜21:54 | [貨物列車](servers/vcr-story/2026-12-24_2133_train_snow-rabbit/README.md) | 桃ギャング（Snow Rabbit） | 鉄橋での列車の爆破、貨車からの金塊の回収、ヘリの墜落と海での逃走 |
| VCR STORY | 2026/12/25 0:19〜0:45 | [メイズ銀行](servers/vcr-story/2026-12-25_0011_maze_paulownia-crane/README.md) | 紫ギャング（Paulownia Crane） | 屋上と車庫への同時突入、走る警察車からの脱出、紫のヘリの回収 |

位置の精度は、場面によって違います。宝石店・飛行場・パシフィック銀行・貨物列車・メイズ銀行は、徒歩と車で画面の読み取りに出る癖を直してあります。先に作ったユニオン銀行と客船は直していないので、3〜10mほど前後にずれている所があります。

## フォルダの分け方

```
servers/<サーバー>/<日付_時刻_犯罪_組織>/   場面ごとのデータ（例 vcr-story/2026-12-17_2020_jewelry_shenrir）
servers/<サーバー>/server.json            サーバーの名前と説明
catalog.json                              選ぶ画面の一覧（自動で作る）
skills/gta-rp-3d-replay/                  場面を作るためのスキル。手順、測定の道具、画面、地図の置き場所
index.html  viewer  maps                  上のスキルの中身への近道（シンボリックリンク）
```

画面と地図は1つだけで、全部の場面が同じ物を使います。

## 場面を足すとき

1. `servers/<サーバー>/<日付_時刻_犯罪_組織>/` を作る。新しいサーバーなら `server.json` も置く
2. [下書きを作る](skills/gta-rp-3d-replay/references/auto.md)（`auto.py`。macOS だけ）。AI が各配信の画面を1回見て、時計やミニマップの場所を `screens.json` に書く。それを渡すと、機械が時計・位置・ダウン・同乗を読み、見直す所の一覧を出す
3. [スキルの手順](skills/gta-rp-3d-replay/SKILL.md)に沿って、見直す所・店内・階・切り抜き・説明を足し、`data.js`・`map.js`・`tracks.js` を仕上げる
4. 点検して、一覧に載せる

```bash
node skills/gta-rp-3d-replay/scripts/director.mjs servers/<サーバー>/<場面>
```

```bash
node skills/gta-rp-3d-replay/scripts/check_data.mjs servers/<サーバー>/<場面>/data.js
```

```bash
node skills/gta-rp-3d-replay/scripts/catalog.mjs .
```

手元で使っている地図はロスサントスの街（x −2300〜1504、y −3504〜600）です。`maps/los-santos-north` には、地面の高さと区分だけを北の山（y 2808）まで広げた物があります（建物の形は街の中だけ）。その外で起きた事件は、`terrain.py` と `make_mask.py` で地図を足す所から始めます。

## 入れていない物

次の物は `.gitignore` で外してあります。

- **GTA5 のデータから作った地図**（区分・地表と屋根の高さ・建物の形・床の形）。権利は Rockstar Games にあり、再配布の許可を確認できていません。無くても 3D は開けますが、地面はおおまかになり、街の建物とユニオン銀行の地下は出ません。作り方は [maps/README.md](skills/gta-rp-3d-replay/assets/maps/README.md) にあります
- 配信の映像・コマと、そこから作った照合用の手本
- FollowBoard の位置の記録の写し

## 権利について

非公式のファンによる再現です。Grand Theft Auto V の権利は Rockstar Games に、各配信の権利は配信者にあります。
