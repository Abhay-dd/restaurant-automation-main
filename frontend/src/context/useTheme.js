import { useCallback, useEffect, useState } from 'react'

// Theme: 'light' | 'dark' | 'system' (follows the OS). Stored per browser; applied as <html data-theme>.
const KEY = 'theme'
const media = () => window.matchMedia('(prefers-color-scheme: dark)')
const resolve = (pref) => (pref === 'system' ? (media().matches ? 'dark' : 'light') : pref)

export function applyTheme(pref) {
  const theme = resolve(pref)
  document.documentElement.dataset.theme = theme
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#1c1917' : '#ffffff')
}

export default function useTheme() {
  const [pref, setPref] = useState(() => localStorage.getItem(KEY) || 'light')
  useEffect(() => {
    applyTheme(pref)
    localStorage.setItem(KEY, pref)
    if (pref !== 'system') return undefined
    const m = media()
    const on = () => applyTheme('system')
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [pref])
  const resolved = typeof document !== 'undefined' ? document.documentElement.dataset.theme || resolve(pref) : 'light'
  const toggle = useCallback(() => setPref(resolve(pref) === 'dark' ? 'light' : 'dark'), [pref])
  return { pref, setPref, resolved, toggle }
}
