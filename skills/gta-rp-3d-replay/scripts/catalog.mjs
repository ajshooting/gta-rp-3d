// 選ぶ画面（index.html）に出す一覧 catalog.json を作る。場面を足したり、data.js の SCENE.meta を直したら走らせる
//   node catalog.mjs <リポジトリのフォルダ>
// servers/<サーバー>/server.json = { name, note }、servers/<サーバー>/<場面>/data.js の SCENE.meta = { crime, group, result, date, time }
import { readdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { pathToFileURL } from 'node:url';
const root = resolve(process.argv[2] || '.'), S = join(root, 'servers'), servers = []; let bad = 0;
const dirs = (p) => readdirSync(p, { withFileTypes: true }).filter((d) => d.isDirectory() && /^[\w-]+$/.test(d.name)).map((d) => d.name).sort();
for (const id of dirs(S)) {
  const f = join(S, id, 'server.json'), info = existsSync(f) ? JSON.parse(readFileSync(f, 'utf8')) : { name: id }, scenes = [];
  for (const sc of dirs(join(S, id))) {
    const lack = ['data.js', 'tracks.js', 'map.js', 'plan.js'].filter((n) => !existsSync(join(S, id, sc, n)));
    if (lack.length) { bad++; console.log('NG', `${id}/${sc}`, '足りないファイル:', lack.join(' ')); continue; }
    const { SCENE, ACTORS } = await import(pathToFileURL(join(S, id, sc, 'data.js'))), m = SCENE.meta || {};
    for (const k of ['crime', 'group', 'date', 'time']) if (!m[k]) { bad++; console.log('NG', `${id}/${sc}`, `SCENE.meta.${k} が無い`); }
    scenes.push({ id: sc, title: m.title || SCENE.title, ...m, people: ACTORS.length, minutes: Math.round((SCENE.end - SCENE.start) / 60) });
  }
  scenes.sort((a, b) => (b.date + b.time.padStart(12, '0')).localeCompare(a.date + a.time.padStart(12, '0')));
  servers.push({ id, ...info, scenes });
}
writeFileSync(join(root, 'catalog.json'), JSON.stringify({ servers }, null, 1) + '\n');
console.log(servers.map((s) => `${s.name}: ${s.scenes.length}件`).join(' / ')); process.exitCode = bad ? 1 : 0;
