// 公開用の一式を作る（GitHub Pages に出す物。.github/workflows/pages.yml が push のたびに走らせる）
//   node site.mjs <リポジトリのフォルダ> <出力先（まだ無いフォルダ）>
// 選ぶ画面・ビューア・catalog.json の場面から、読み込むファイルをたどって、使う物だけを写す。測った途中の物（build/）やメモは入れない
// 地図は公開用の map.flat.js を map.js として入れる。.gitignore で外した物（ゲームのデータから作った地図など）を使っていたら、作らずに止まる
import { readFileSync, writeFileSync, existsSync, mkdirSync, realpathSync } from 'node:fs';
import { resolve, join, dirname, relative, posix } from 'node:path';
import { execFileSync } from 'node:child_process';
const [root, out] = process.argv.slice(2).map((p) => resolve(p));
if (!out) { console.log('使い方: node site.mjs <リポジトリのフォルダ> <出力先>'); process.exit(2); }
if (existsSync(out)) { console.log('NG 出力先がもうある:', out); process.exit(2); }
const real = realpathSync(root), git = new Set(execFileSync('git', ['-C', root, 'ls-files', '-z', '-co', '--exclude-standard'], { encoding: 'utf8', maxBuffer: 1e8 }).split('\0'));
const files = new Map(), bad = [];
function add(to, from = to) { // to = 公開先での場所、from = 元の場所
  if (files.has(to)) return;
  if (!existsSync(join(root, from))) { bad.push(`${from} が無い`); return; }
  if (!git.has(relative(real, realpathSync(join(root, from))))) { bad.push(`${from} は git に入れない物なので、公開できない`); return; }
  const s = readFileSync(join(root, from)); files.set(to, s);
  if (/\.(js|html)$/.test(to)) for (const m of s.toString().matchAll(/(?:from |import |import\()'(\.[^']+)'/g)) add(posix.join(posix.dirname(to), m[1]));
}
for (const f of ['index.html', 'catalog.json', 'viewer/index.html']) add(f);
for (const s of JSON.parse(readFileSync(join(root, 'catalog.json'), 'utf8')).servers) for (const { id } of s.scenes) {
  const d = `servers/${s.id}/${id}/`; for (const f of ['data.js', 'plan.js', 'map.flat.js']) add(d + f); add(d + 'map.js', d + 'map.flat.js');
}
if (bad.length) { console.log(bad.map((b) => 'NG ' + b).join('\n')); process.exit(1); }
for (const [f, s] of files) { mkdirSync(dirname(join(out, f)), { recursive: true }); writeFileSync(join(out, f), s); }
console.log(`${files.size}ファイル、${([...files.values()].reduce((a, s) => a + s.length, 0) / 1e6).toFixed(1)}MB → ${out}`);
