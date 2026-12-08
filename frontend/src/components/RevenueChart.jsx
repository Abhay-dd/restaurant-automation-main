import { useMemo, useState } from 'react'
import { inr, todayIST } from '../api/services'

// Revenue by day (dataviz skill): one series, so one hue (the action colour, validated on light and dark
// surfaces), no legend, the title names it. Thin bars with a 2px gap and 4px rounded tops on a zero
// baseline, a recessive grid, and a tooltip on hover or focus. The "By day" table stays as the accessible view.
const DAY = 86400000
const iso = (t) => new Date(t).toISOString().slice(0, 10)
const short = (d) => new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
const compact = (n) => (n >= 100000 ? `₹${(n / 100000).toFixed(n >= 1000000 ? 0 : 1)}L` : n >= 1000 ? `₹${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : `₹${Math.round(n)}`)
function niceMax(v) {
  if (v <= 0) return 1000
  const p = 10 ** Math.floor(Math.log10(v))
  return [1, 1.5, 2, 3, 4, 5, 6, 8, 10].map((m) => m * p).find((m) => m >= v)
}

export default function RevenueChart({ daily, start, end }) {
  const [hover, setHover] = useState(null)
  const days = useMemo(() => {
    const byDate = Object.fromEntries(daily.map((d) => [d.date, d]))
    const last = Math.min(Date.parse(end), Date.parse(todayIST()))
    const out = []
    for (let t = Date.parse(start); t <= last && out.length < 92; t += DAY) {
      const d = iso(t)
      out.push({ date: d, revenue: Number(byDate[d]?.revenue || 0), bills: byDate[d]?.bills || 0 })
    }
    return out
  }, [daily, start, end])
  if (days.length < 2) return null

  const max = niceMax(Math.max(...days.map((d) => d.revenue)))
  const ticks = [max, max / 2, 0]
  const every = Math.ceil(days.length / 6)
  const total = days.reduce((s, d) => s + d.revenue, 0)
  const best = days.reduce((a, b) => (b.revenue > a.revenue ? b : a))

  return (
    <figure className="rev-chart" aria-label={`Revenue by day, ${short(days[0].date)} to ${short(days.at(-1).date)}: total ${inr(total)}, best day ${short(best.date)} at ${inr(best.revenue)}. Daily figures are in the By day table.`}>
      <figcaption><h3>Revenue by day</h3></figcaption>
      <div className="rev-plot" aria-hidden="true">
        <div className="rev-y">{ticks.map((t) => <span key={t}>{compact(t)}</span>)}</div>
        <div className="rev-area">
          {ticks.map((t) => <div key={t} className="rev-grid" style={{ bottom: `${(t / max) * 100}%` }} />)}
          <div className="rev-bars" style={{ gridTemplateColumns: `repeat(${days.length}, minmax(0, 1fr))` }}>
            {days.map((d, i) => (
              <div key={d.date} className="rev-col" onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                <div className={`rev-bar ${hover === i ? 'on' : ''}`} style={{ height: d.revenue ? `max(2px, ${(d.revenue / max) * 100}%)` : 0 }} />
                {hover === i && (
                  <div className={`rev-tip ${i > days.length * 0.6 ? 'left' : ''}`}>
                    <strong>{short(d.date)}</strong>
                    <span className="num">{inr(d.revenue)}</span>
                    <span>{d.bills} bill{d.bills === 1 ? '' : 's'}</span>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
        <div />
        <div className="rev-x" style={{ gridTemplateColumns: `repeat(${days.length}, minmax(0, 1fr))` }}>
          {days.map((d, i) => <span key={d.date}>{(i % every === 0 || i === days.length - 1) && (i === days.length - 1 || days.length - 1 - i >= every) ? short(d.date) : ''}</span>)}
        </div>
      </div>
    </figure>
  )
}
