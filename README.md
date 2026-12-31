# GTA RP 3D再現

[![宝石店強盗の3D再現。ヘリが飛ぶ街から店の中へ降りていき、警察の突入を見て、また空へ戻る](docs/jewelry.webp)](https://ajshooting.github.io/gta-rp-3d/viewer/?scene=vcr-story/2026-12-17_2020_jewelry_shenrir)

VCR STORY の宝石店強盗、20:34 から3分間の早送り。屋上で見張りが倒れ、2人がバイクで逃げ、警察が店へ突入するところです。画像を押すと、この場面が開きます。

[![飛行場強盗のヘリ4機の軌跡を、東西・南北・高度の3つの軸に描いた図。空港と桃ギャングの拠点の上を飛び回り、4機とも北の山へ向かう](docs/helicopters.webp)](https://ajshooting.github.io/gta-rp-3d/viewer/?scene=vcr-story/2026-12-19_0150_airport_snow-rabbit)

3Dにする前のデータです。飛行場強盗のヘリ4機の動きで、点は配信の画面から5秒おきに読んだ位置と高度（583点）、線はそれをつないだ経路、灰色は真下に落とした影です。高さは4倍に伸ばしています。

GTA RP の事件を、関係者の配信から位置・高度・生死を測って、時刻どおりに動く3Dにしたものです。サーバーや犯罪の種類を選んで見られます。別のサーバー・別の事件も、同じ形で足せます。

## 見かた

公開している版は https://ajshooting.github.io/gta-rp-3d/ です。街は、配れるデータだけで作った簡略版です（下の「公開の仕組み」）。

手元で開くときは、このフォルダでサーバーを起動します。

```bash
python3 -m http.server 8790 --bind 127.0.0.1
```

http://localhost:8790/ を開くと、場面を選ぶ画面が出ます。`index.html` を直接ダブルクリックしても動きません。three.js を CDN から読むので、インターネット接続が要ります。

画面の使い方は [MANUAL.md](MANUAL.md) にあります。

### Windows で使うとき

`index.html`・`viewer`・`maps` はシンボリックリンクです。Windows の設定で「開発者モード」を入れてから、リンクも取り出すように複製します。

```bash
git clone -c core.symlinks=true https://github.com/ajshooting/gta-rp-3d
```

サーバーは、`python3` の代わりに `uv` でも起動できます。

```bash
uv run python -m http.server 8790 --bind 127.0.0.1
```

場面を作る道具も Windows で動くように作ってあります。初めての機械では、先に次の1行で試します（自分で描いた地図を使うので、ゲームの地図は要りません）。

```bash
uv run skills/gta-rp-3d-replay/scripts/selftest.py
```

## 入っている場面

| サーバー | 日時 | 事件 | 組織 | 見どころ |
| --- | --- | --- | --- | --- |
| VCR STORY | 2026/12/17 20:23〜20:40 | [宝石店](servers/vcr-story/2026-12-17_2020_jewelry_shenrir/README.md) | 赤ギャング（SHENRIR） | 屋上の見張り、店内への突入、3方向への逃走 |
| VCR STORY | 2026/12/19 0:10〜1:00 | [ユニオン銀行](servers/vcr-story/2026-12-19_0010_union_shenrir/README.md) | 赤ギャング（SHENRIR） | 地下の籠城と脱出 |
| VCR STORY | 2026/12/19 0:17〜0:40 | [客船](servers/vcr-story/2026-12-19_0017_cruise_foxy-tempest/README.md) | 巫神チーム（Foxy Tempest） | ヘリの撃ち合い |
| VCR STORY | 2026/12/19 1:47〜2:04 | [飛行場](servers/vcr-story/2026-12-19_0150_airport_snow-rabbit/README.md) | 桃ギャング（Snow Rabbit） | 貨物機への突入、拠点での籠城、北の山までのヘリの追跡 |
| VCR STORY | 2026/12/19 22:32〜23:09 | [オイルリグ](servers/vcr-story/2026-12-19_2232_oil-rig_shenrir/README.md) | 赤ギャング（のちの SHENRIR） | 沖のリグでの撃ち合い、ヘリでの脱出、海に落ちた仲間を川まで追う救出 |
| VCR STORY | 2026/12/24 1:38〜2:13 | [パシフィック銀行](servers/vcr-story/2026-12-24_0140_pacific_capella/README.md) | 青ギャング（Capella） | 地下の金庫、屋上の取り合い、倒れた仲間の奪い返し |
| VCR STORY | 2026/12/24 21:33〜21:54 | [貨物列車](servers/vcr-story/2026-12-24_2133_train_snow-rabbit/README.md) | 桃ギャング（Snow Rabbit） | 鉄橋での列車の爆破、貨車からの金塊の回収、ヘリの墜落と海での逃走 |
| VCR STORY | 2026/12/24 22:05〜22:33 | [エアドロップ](servers/vcr-story/2026-12-24_2206_airdrop_capella/README.md) | 青ギャング（Capella）・紫・桃・湯ノ原幕府 | 4つの組の荷物の取り合い、ヘリどうしの衝突、荷物を持って倒れた人の奪い合い |
| VCR STORY | 2026/12/25 0:19〜0:45 | [メイズ銀行](servers/vcr-story/2026-12-25_0011_maze_paulownia-crane/README.md) | 紫ギャング（Paulownia Crane） | 屋上と車庫への同時突入、走る警察車からの脱出、紫のヘリの回収 |
| VCR STORY | 2026/12/26 21:04〜21:36 | [大型貨物船](servers/vcr-story/2026-12-26_2104_cargo-ship_shenrir/README.md) | 赤ギャング（SHENRIR） | 高速道路の上からの包囲、ヘリでの脱出と墜落、仲間を助けに戻る2度目の撃ち合い |
| VCR STORY | 2026/12/27 22:20〜23:01 | [サーバールーム](servers/vcr-story/2026-12-27_2226_server-room_paulownia-crane/README.md) | 紫ギャング（Paulownia Crane） | 地下のサーバー室での籠城、ヘリでの脱出、2km北の風力発電所への寄り道 |

位置の精度は、場面によって違います。宝石店・飛行場・パシフィック銀行・貨物列車・メイズ銀行・大型貨物船・サーバールーム・客船は、徒歩と車で画面の読み取りに出る癖を直してあります。先に作ったユニオン銀行は直していないので、3〜10mほど前後にずれている所があります。オイルリグは、リグの中の位置が数m、海の上のボートの道すじが推定です。エアドロップは、同じ車やヘリの2人を別々に測ると、中央値で約13mの差があります（速く走っている間のずれが中心です）。

## フォルダの分け方

```
servers/<サーバー>/<日付_時刻_犯罪_組織>/   場面ごとのデータ（例 vcr-story/2026-12-17_2020_jewelry_shenrir）
servers/<サーバー>/server.json            サーバーの名前と説明
servers/<サーバー>/tunnels.json           地図に無い道とトンネル（中心線と高さ。経路を作るときに使う）
catalog.json                              選ぶ画面の一覧（自動で作る）
skills/gta-rp-3d-replay/                  場面を作るためのスキル。手順、測定の道具、画面、地図の置き場所
index.html  viewer  maps                  上のスキルの中身への近道（シンボリックリンク）
```

画面と地図は1つだけで、全部の場面が同じ物を使います。

## 場面を足すとき

スクリプトを動かすには、Node.js 18 以上と [uv](https://docs.astral.sh/uv/) が要ります（動く画像を作る `gif.mjs` だけは Node.js 22 以上）。

1. `servers/<サーバー>/<日付_時刻_犯罪_組織>/` を作る。新しいサーバーなら `server.json` も置く
2. [下書きを作る](skills/gta-rp-3d-replay/references/auto.md)（`auto.py`）。AI が各配信の画面を1回見て、時計やミニマップの場所を `screens.json` に書く。それを渡すと、機械が時計・位置・ダウン・同乗を読み、見直す所の一覧を出す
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

## 公開の仕組み

`main` に push すると、[GitHub Actions](.github/workflows/pages.yml) がデータを点検し、使うファイルだけを集めて（`site.mjs`）、GitHub Pages に出します。リポジトリの Settings → Pages で、Source を「GitHub Actions」にしておきます。測る途中の材料（`build/`）やメモは出しません。

公開する街は、ゲームの3Dの形を使わず、[flat.py](skills/gta-rp-3d-replay/scripts/flat.py) が次の物だけから作ります。

- 道路・海・建物の輪郭：GTA5 の平面の地図の画像から写した区分。画像そのものは入れていない。街は2m、遠くは6mの細かさ
- 建物の高さ：屋上に人が立っていた所は、その人の高さ。ほかは、真上から見た写真に写った影の長さから計算した値。写真そのものは入れていない（[shadow.py](skills/gta-rp-3d-replay/scripts/shadow.py)）
- 坂：車や人が通った所の高さをつないだ、おおまかな形
- ユニオン銀行の地下：人が通った所のまわりだけ
- 貨物船・高架・橋・港のコンテナの山（場面のフォルダの `ship.js` `decks.js`）：手元の床のデータから高さと位置を読み取り、箱と板に描き直した物。元の3Dのデータは入れていない

人の高さは、もともと手元の床のデータに合わせて決めた値です。手元に地図があるときは、手元の地図のほうで開きます。公開する見え方を手元で見るには、アドレスの後ろに `&map=flat` を付けます。

場面を足したら、場面のフォルダに `map.flat.js` を置き（ほかの場面から写す）、街を作り直してから、公開する一式が作れるか試します。

```bash
uv run skills/gta-rp-3d-replay/scripts/flat.py .
```

```bash
node skills/gta-rp-3d-replay/scripts/site.mjs . _site
```

## 入れていない物

次の物は `.gitignore` で外してあります。

- **GTA5 の3Dのデータから作った地図**（地表と屋根の高さ・建物の形・床の形）と、地図の画像。権利は Rockstar Games にあり、再配布の許可を確認できていません。無いときは、公開用の簡略版の街で開きます。作り方は [maps/README.md](skills/gta-rp-3d-replay/assets/maps/README.md) にあります
- 配信の映像・コマと、そこから作った照合用の手本
- FollowBoard の位置の記録の写し

## 外部サイト

GTA RP の配信者が街のどこにいるかを、地図で見られるサイトです。どれも別の方が作った非公式のもので、このプロジェクトとは関係ありません（2026年12月31日に確認）。

| サイト | 対象 | 見られる物 | ここでの使い道 |
| --- | --- | --- | --- |
| [FollowBoard](https://followboard.jp/events/vcr-story-2026/map) | VCR STORY | 配信者の位置、過去の日の再生、配信 | 参加者と配信の一覧、測るときの当たり付け。画面から測れない所は、この位置の記録（粗い）で補った |
| [にじGTAライバーMAP](https://ide-an.github.io/nijigta-livers-map/) | にじGTA（2024年6月） | ライバーの動きの再生 | 番地の数字から位置を測る考え方を、[技術資料](https://github.com/ide-an/nijigta-livers-map/blob/main/doc/technical_detail.md)から参考にした |
| [holoGTA 位置マップ](https://hologta-map.pages.dev/) | holoGTA（2024年9月） | ホロメンの動きの再生、その時刻の動画 | 使っていない |
| [ふくまど！](https://fukumado.jp/game-map/) | ストグラ、VCR GTA | 配信者の位置、過去7日の再生、配信を並べて見る | 使っていない |
| [gtaservers.org](https://gtaservers.org/nopixel) | NoPixel | 配信者の位置、過去の再生、配信を並べて見る | 使っていない |
| [Splitlight](https://splitlight.vincentmay.com/map) | NoPixel | 配信者の位置、近くにいる人の配信を並べて見る | 使っていない |
| [Lofi NoPixel](https://lofi-nopixel.com/map) | NoPixel | 配信者の位置、ギャングの一覧、クリップ | 使っていない |
| [NoPixel TV](https://nopixeltv.live/) | NoPixel | 配信者の位置、近くの人の配信への自動の切り替え | 使っていない |
| [NoPixel Link](https://nopixellink.dev/) | NoPixel | 街のニュース・事件・登場人物の一覧、地図 | 使っていない |
| [NoPixel Map Companion](https://github.com/VoidSector/NoPixel-Map-Companion) | NoPixel | gtaservers.org の位置を見る Windows アプリ。過去の記録つき | 使っていない |

## 権利について

非公式・非営利の、ファンによる再現です。Rockstar Games、VCR STORY の運営、配信者のみなさんとは関係ありません。Grand Theft Auto V の権利は Rockstar Games に、各配信の権利は配信者にあります。

自作のスクリプト・ビューア・手順書（スキル一式）は MIT License で使えます。地図・場面のデータ・画像は対象外です。くわしい範囲は [LICENSE](LICENSE) にあります。
