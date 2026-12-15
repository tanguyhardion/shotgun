import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { join, relative, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig, type Plugin } from 'vite'

const WEB = fileURLToPath(new URL('.', import.meta.url))
// What the page is built from. Keep in step with SOURCES in tests/test_ui_build.py.
const SOURCES = ['index.html', 'package.json', 'package-lock.json', 'tsconfig.json', 'vite.config.ts', 'src', 'public']

function files(path: string): string[] {
  return statSync(path).isDirectory() ? readdirSync(path).flatMap((n) => files(join(path, n))) : [path]
}

/** A hash of every source file of the page, with line endings normalized so a Windows checkout agrees.
 *  tests/test_ui_build.py computes it again from web/: when the two differ, ui/ wasn't rebuilt. */
function sourceHash(): string {
  const h = createHash('sha256')
  const rels = SOURCES.flatMap((s) => files(join(WEB, s)))
    .map((f) => relative(WEB, f).split(sep).join('/'))
    .sort()
  for (const rel of rels) {
    const data = Buffer.from(readFileSync(join(WEB, rel)).toString('latin1').replace(/\r\n/g, '\n'), 'latin1')
    h.update(rel + '\0')
    h.update(data)
    h.update('\0')
  }
  return h.digest('hex')
}

/** Writes ui/build.json: the hash of the sources this build came from. */
const sourceStamp: Plugin = {
  name: 'shotgun-source-stamp',
  closeBundle() {
    writeFileSync(join(WEB, '../ui/build.json'), JSON.stringify({ source: sourceHash() }, null, 2) + '\n')
  },
}

// Builds into ../ui, which is committed: the app loads ui/index.html and needs no Node.
export default defineConfig({
  base: './',
  plugins: [react(), tailwindcss(), sourceStamp],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  build: { outDir: '../ui', emptyOutDir: true, chunkSizeWarningLimit: 2000 },
})
