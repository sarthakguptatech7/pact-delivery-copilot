import { cp, mkdir, readdir, readFile, rm, stat } from 'node:fs/promises';
import { resolve, join } from 'node:path';

const root = resolve(import.meta.dirname, '..');
const out = join(root, 'dist');
await readFile(join(root, 'web', 'index.html'), 'utf8');
await rm(out, { recursive: true, force: true });
await mkdir(out, { recursive: true });
await cp(join(root, 'web'), out, { recursive: true });
await mkdir(join(out, 'evidence'), { recursive: true });
for (const name of await readdir(join(root, 'evidence'))) {
  if (!name.endsWith('.json') || /secret|token|credential/i.test(name)) continue;
  const path = join(root, 'evidence', name);
  if ((await stat(path)).isFile()) await cp(path, join(out, 'evidence', name));
}
console.log(JSON.stringify({ directory: out, mode: 'recorded-run-viewer', note: 'Live MCP execution runs in the included local Python application.' }));
