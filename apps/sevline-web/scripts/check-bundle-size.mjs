// Fails the build if the JavaScript a first-time visitor downloads grows past budget.
// A size check only works if it is enforced; otherwise it is a number nobody reads.
//
//   npm run size --workspace @sevline/client      (after a build)
import { gzipSync } from 'node:zlib';
import { readFile, readdir } from 'node:fs/promises';
import path from 'node:path';

const DIST = new URL('../dist/assets/', import.meta.url);

// DESIGN.md §6: "initial JS under ~200 KB gzipped". The entry chunk is what a visitor
// pays before anything renders; lazy route chunks are budgeted separately and loosely,
// because the landing page carries its animation library and nobody waits on it twice.
const BUDGETS = { entry: 200 * 1024, route: 120 * 1024 };

const kb = (bytes) => `${(bytes / 1024).toFixed(1)} KB`;

const files = (await readdir(DIST)).filter((f) => f.endsWith('.js'));
if (!files.length) {
  console.error('No JS in dist/assets. Run `npm run build` first.');
  process.exit(1);
}

const sized = await Promise.all(
  files.map(async (file) => {
    const bytes = await readFile(path.join(DIST.pathname, file));
    // The entry chunk is the one Vite names `index-*`; everything else is a route or a
    // shared chunk that only loads when something imports it.
    return { file, gzip: gzipSync(bytes, { level: 9 }).length, entry: file.startsWith('index-') };
  }),
);
sized.sort((a, b) => b.gzip - a.gzip);

let failed = false;
for (const { file, gzip, entry } of sized) {
  const budget = entry ? BUDGETS.entry : BUDGETS.route;
  const over = gzip > budget;
  failed ||= over;
  const tag = entry ? 'entry' : 'route';
  console.log(
    `${over ? 'FAIL' : ' ok '}  ${tag.padEnd(5)} ${kb(gzip).padStart(9)} / ${kb(budget).padStart(9)}  ${file}`,
  );
}

const total = sized.filter((s) => s.entry).reduce((sum, s) => sum + s.gzip, 0);
console.log(`\nInitial JS (gzipped): ${kb(total)} of ${kb(BUDGETS.entry)}`);

if (failed) {
  console.error('\nBundle budget exceeded. Split the route, or raise the budget deliberately.');
  process.exit(1);
}
