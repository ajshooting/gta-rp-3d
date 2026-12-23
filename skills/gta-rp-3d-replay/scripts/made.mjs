// 台本がどのデータから作られたかの印（data.js と tracks.js の中身から）。director.mjs が書き、check_data.mjs が比べる
import { createHash } from 'node:crypto'; import { readFileSync } from 'node:fs'; import { join } from 'node:path';
export const madeOf = (dir) => ['data.js', 'tracks.js'].reduce((h, f) => h.update(readFileSync(join(dir, f))), createHash('sha1')).digest('hex').slice(0, 10);
