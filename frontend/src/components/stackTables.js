// Tables that don't fit become cards (one card per row, each value labelled with its column).
// A table is stacked when (a) the viewport is a phone (<= 600px), or (b) it would overflow its card at the
// current width: so a wide table stacks on a tablet or small laptop too, and stays a table when there is room.
// CSS can't read a column header from a cell, so each <th> text is copied onto its cells as data-label.
const PHONE = '(max-width: 767px)'

function label(table) {
  const heads = [...(table.tHead?.rows[0]?.cells || [])].map((th) => th.textContent.trim())
  for (const body of table.tBodies) for (const row of body.rows) {
    [...row.cells].forEach((td, i) => { const t = heads[i] ?? ''; if (td.dataset.label !== t) td.dataset.label = t })
  }
}

function fit(table) {
  if (matchMedia(PHONE).matches) { table.classList.add('is-stacked'); return }
  const box = table.parentElement
  table.classList.remove('is-stacked') // measure the normal table layout
  // tables bleed into the card padding, so test whether the card itself overflows, not just the table
  if (table.scrollWidth > box.clientWidth + 1 || box.scrollWidth > box.clientWidth + 1) table.classList.add('is-stacked')
}

function run(root) {
  for (const t of root.querySelectorAll('table:has(> thead)')) { label(t); fit(t) }
}

export function watchStackedTables(root) {
  let frame = 0
  const schedule = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(() => run(root)) }
  const mo = new MutationObserver(schedule) // content changes (attribute changes are not watched, so no loops)
  mo.observe(root, { childList: true, subtree: true, characterData: true })
  const ro = new ResizeObserver(schedule) // viewport / layout width changes
  ro.observe(root)
  schedule()
  return () => { mo.disconnect(); ro.disconnect(); cancelAnimationFrame(frame) }
}
