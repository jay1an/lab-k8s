import { memo, useEffect, useState } from 'react'
import { ArrowRight } from 'lucide-react'
import { useLocation } from 'react-router-dom'
import { BrandMark, ThemeButton } from '../components/AppShell'
import { copy } from '../i18n/zh'
import { coderLoginHref } from '../lib/session'
import { clearTrainingEntry, rememberTrainingEntry } from '../lib/trainingEntry'
import './signin.css'

// A fixed two-variable surface, drawn only on the sign-in screen.
// Paint one strip at a time so the front of a peak hides its far side.
const Surface = memo(function Surface() {
  const rows = 27, cols = 42
  function point(i: number, j: number) {
    const x = (i / cols - .5) * 6, y = (j / rows - .5) * 4
    const bump = (a: number, b: number, w: number) =>
      Math.exp(-((x - a) ** 2 + (y - b) ** 2) / w)
    const z = 96 * bump(.65, -.45, 1.1) + 48 * bump(-1.38, .27, .82) - 16 * bump(.1, .9, .6)
    return [206 + x * 53 - y * 22, 112 + x * 8 + y * 15 - z].map(n => n.toFixed(1)).join(',')
  }
  const grid = Array.from({length:rows + 1}, (_, j) => Array.from({length:cols + 1}, (_, i) => point(i,j)))
  return <svg className="entry-surface" viewBox="0 0 412 174" fill="none" stroke="currentColor"
    strokeWidth=".9" strokeLinejoin="round" aria-hidden="true">
    {grid.slice(1).map((row, j) => {
      const last = grid[j]
      return <g key={j}>
        <polygon points={[...last, ...[...row].reverse()].join(' ')} />
        <path d={row.map((p,i) => 'M' + last[i] + 'L' + p).join('')} />
      </g>
    })}
  </svg>
})

export function SignInPage({ expired }: { expired: boolean }) {
  const { pathname, hash, search } = useLocation()
  const terminal = !expired && pathname === '/training/new' && hash.startsWith('#train=') && !new URLSearchParams(search).has('from')
  const [id] = useState(() => globalThis.crypto?.randomUUID?.() ?? 'unavailable')
  const href = coderLoginHref(terminal ? '/lab/training/new?draft=' + id : undefined)
  useEffect(() => { clearTrainingEntry() }, [])
  return <main className="entry-page">
    <section className="entry-sheet" aria-labelledby="entry-heading">
      <header>
        <BrandMark />
        <h1 id="entry-heading">{copy.app.name}</h1>
        <ThemeButton />
      </header>
      <Surface />
      {expired ? <p role="status">{copy.errors.session}</p> :
        terminal ? <p>登录后继续创建 GPU 任务</p> : null}
      <a className="btn btn-primary" href={href} onClick={() => {
        if (terminal) rememberTrainingEntry(id, hash)
      }}>
        {copy.errors.signIn}<ArrowRight aria-hidden="true" />
      </a>
    </section>
  </main>
}
