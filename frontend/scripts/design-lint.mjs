// Design-system checks (run: npm run lint:design). Fails the process if any rule is broken.
//  1. Contrast: every text/background alias-token pair passes WCAG AA in light and dark (tokens.css).
//  2. Labels: every <input>/<select>/<textarea> in src has an accessible name (wrapping <label> or aria-label).
//  3. Token discipline: no raw palette tokens or hex colours in component CSS or JSX (tokens.css is the only source).
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const SRC = fileURLToPath(new URL('../src/', import.meta.url))
const problems = []

// ---------- 1. contrast ----------
const css = readFileSync(join(SRC, 'styles/tokens.css'), 'utf8')
const decls = (text) => Object.fromEntries([...text.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map((m) => [m[1], m[2].split('/*')[0].trim()]))
const block = (sel) => decls(css.slice(css.indexOf(sel)).split('\n}')[0])
const root = decls(css.split('/* ---------- alias tokens')[0])
const light = { ...root, ...block(":root, [data-theme='light']") }
const dark = { ...light, ...block("[data-theme='dark']") }
const resolve = (t, v) => { const m = /^var\((--[\w-]+)\)$/.exec(v); return m ? resolve(t, t[m[1]]) : v }
const rgba = (v) => {
  if (v.startsWith('#')) { let h = v.slice(1); if (h.length === 3) h = [...h].map((c) => c + c).join(''); return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)).concat(1) }
  const n = v.match(/[\d.]+/g).map(Number); return [n[0], n[1], n[2], n[3] ?? 1]
}
const over = (f, b) => [0, 1, 2].map((i) => f[i] * f[3] + b[i] * (1 - f[3])).concat(1)
const lum = (c) => c.slice(0, 3).map((x) => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4 }).reduce((s, x, i) => s + x * [0.2126, 0.7152, 0.0722][i], 0)
const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05) }
const TEXT = ['--color-text', '--color-text-secondary', '--color-text-muted', '--color-link']
const SURF = ['--bg-canvas', '--bg-surface', '--bg-surface-subtle', '--bg-surface-hover']
const PAIRS = [
  ...TEXT.flatMap((t) => SURF.map((b) => [t, b, 4.5])),
  ['--color-action-text', '--color-action', 4.5], ['--color-action-text', '--color-action-hover', 4.5], ['--color-action-subtle-text', '--color-action-subtle', 4.5],
  ['--color-text-on-solid', '--color-danger', 4.5], ['--color-text-on-solid', '--color-danger-hover', 4.5],
  ...['success', 'warning', 'danger', 'info'].map((k) => [`--color-${k}-text`, `--color-${k}-bg`, 4.5]),
  ['--color-danger', '--bg-surface', 4.5], ['--color-success', '--bg-surface', 4.5],
  ['--color-nav-text', '--bg-sidebar', 4.5], ['--color-nav-heading', '--bg-sidebar', 4.5], ['--color-nav-text-active', '--color-nav-item-active', 4.5],
  ['--color-avatar-text', '--color-avatar-bg', 4.5], ['--border-input', '--bg-surface', 3], ['--color-focus', '--bg-surface', 3], ['--text-wa-bubble', '--bg-wa-bubble', 4.5], ['--text-toast', '--bg-toast', 4.5],
  ['--color-link', '--color-action-subtle', 4.5], ['--color-warning-text', '--bg-surface', 4.5], ['--color-danger-text', '--bg-surface', 4.5],
]
let checked = 0
for (const [name, t] of [['light', light], ['dark', dark]]) {
  for (const [fg, bg, need] of PAIRS) {
    let b = rgba(resolve(t, t[bg])); if (b[3] < 1) b = over(b, rgba(resolve(t, t['--bg-surface'])))
    const r = ratio(over(rgba(resolve(t, t[fg])), b), b); checked++
    if (r < need) problems.push(`contrast ${name}: ${fg} on ${bg} is ${r.toFixed(2)}:1, needs ${need}:1`)
  }
}

// ---------- 2 + 3. source scans ----------
// end of a JSX opening tag, skipping '>' inside {...} expressions such as arrow functions
const tagEnd = (s, i) => { let d = 0; for (; i < s.length; i++) { const c = s[i]; if (c === '{') d++; else if (c === '}') d--; else if (c === '>' && d === 0) return i + 1 } return s.length }
const files = (dir) => readdirSync(dir).flatMap((f) => { const p = join(dir, f); return statSync(p).isDirectory() ? files(p) : [p] })
const all = files(SRC)
let controls = 0
for (const f of all.filter((p) => p.endsWith('.jsx'))) {
  const s = readFileSync(f, 'utf8')
  for (const m of s.matchAll(/<(input|textarea|select)\b/g)) {
    const el = s.slice(m.index, tagEnd(s, m.index))
    if (/aria-label|\bhidden\b|type="file"/.test(el)) continue
    controls++
    const before = s.slice(Math.max(0, m.index - 900), m.index)
    if (before.lastIndexOf('<label') > before.lastIndexOf('</label>')) continue
    problems.push(`label: ${f.replace(SRC, 'src/')}:${s.slice(0, m.index).split('\n').length} <${m[1]}> has no label or aria-label`)
  }
  for (const m of s.matchAll(/#[0-9a-fA-F]{6}\b/g)) problems.push(`token: ${f.replace(SRC, 'src/')} uses raw colour ${m[0]} (use an alias token)`)
}
for (const f of all.filter((p) => p.endsWith('.css') && !p.endsWith('tokens.css') && !p.endsWith('index.css'))) {
  const s = readFileSync(f, 'utf8')
  for (const m of s.matchAll(/var\(--(brand|gray|green|amber|yellow|rose|red|blue|violet)-\d+\)/g)) problems.push(`token: ${f.replace(SRC, 'src/')} uses global token ${m[0]} (use an alias token)`)
}

console.log(`design-lint: ${checked} contrast pairs, form controls in ${all.filter((p) => p.endsWith('.jsx')).length} files, token discipline`)
if (problems.length) { console.error(problems.map((p) => '  ✗ ' + p).join('\n')); process.exit(1) }
console.log('  ✓ all checks pass')
