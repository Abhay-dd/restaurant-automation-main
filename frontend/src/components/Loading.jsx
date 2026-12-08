// Skeleton placeholder shaped like a card of content (loading-states skill: never a blank screen or bare "Loading…").
export default function Loading({ label = 'Getting your data', lines = 3, card = true }) {
  const body = (
    <div aria-busy="true" role="status" className="loading-block">
      <span className="sr-only">{label}…</span>
      <div className="skeleton" style={{ height: 20, width: '40%' }} />
      {Array.from({ length: lines }, (_, i) => <div key={i} className="skeleton" style={{ height: 14, width: `${90 - i * 15}%`, marginTop: 12 }} />)}
    </div>
  )
  return card ? <div className="card">{body}</div> : body
}
