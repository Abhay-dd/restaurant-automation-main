import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { menuApi } from '../api/services'
import ImageField from '../components/ImageField'
import { useAuth } from '../context/AuthContext'
import { promptDialog } from '../components/Dialog'
import { toast } from '../components/Toast'

const EMPTY_DISH = { name: '', category_id: '', price: '', price_half: '', price_quarter: '', veg: false, description: '', image_url: '' }
const optPrice = (v) => (v === '' || v === null || v === undefined ? null : v)

// Blueprint §3.3: everyone reads; the Manager edits; Manager and Kitchen mark dishes sold out.
export default function Menu() {
  const { session } = useAuth()
  const isManager = session.role === 'manager'
  const canSoldOut = ['manager', 'kitchen'].includes(session.role)
  const showPrices = session.role !== 'kitchen' // the kitchen never sees prices (§7.3)
  const [categories, setCategories] = useState([])
  const [dishes, setDishes] = useState([])
  const [catName, setCatName] = useState('')
  const [dish, setDish] = useState(EMPTY_DISH)
  const [editing, setEditing] = useState(null) // dish being edited
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(null) // { type: 'cat' | 'dish', id } while dragging
  const [dropTarget, setDropTarget] = useState(null)

  const load = async () => {
    const [cats, ds] = await Promise.all([menuApi.categories(), menuApi.dishes()])
    setCategories(cats)
    setDishes(ds)
    return cats
  }
  useEffect(() => { load().catch((err) => setError(errorMessage(err))) }, [])

  // Remove is undoable (archive), so no "are you sure?" first: the toast offers Undo.
  const removeDish = async (d) => {
    if (!await run(() => menuApi.updateDish(d.id, { archived: true }))) return
    toast(`${d.name} removed from the menu.`, 'ok', { action: { label: 'Undo', run: () => run(() => menuApi.updateDish(d.id, { archived: false }), `${d.name} is back on the menu.`) } })
  }
  const run = async (fn, okMessage) => {
    setError('')
    setInfo('')
    setBusy(true)
    try {
      const result = await fn()
      await load()
      if (okMessage) toast(typeof okMessage === 'function' ? okMessage(result) : okMessage)
      return true
    } catch (err) {
      setError(errorMessage(err))
      return false
    } finally {
      setBusy(false)
    }
  }

  const addCategory = async (e) => {
    e.preventDefault()
    const name = catName.trim()
    if (!name) return
    const ok = await run(async () => {
      const cat = await menuApi.createCategory({ name, sort_order: categories.length })
      setDish((d) => ({ ...d, category_id: d.category_id || cat.id })) // ready to add dishes to it
    }, `Category “${name}” added.`)
    if (ok) setCatName('')
  }

  const addDish = async (e) => {
    e.preventDefault()
    const ok = await run(
      () => menuApi.createDish({ ...dish, name: dish.name.trim(), description: dish.description.trim() || null,
        price_half: optPrice(dish.price_half), price_quarter: optPrice(dish.price_quarter), image_url: dish.image_url || null }),
      `“${dish.name.trim()}” added to the menu.`,
    )
    if (ok) setDish({ ...EMPTY_DISH, category_id: dish.category_id })
  }

  const saveEdit = async (e) => {
    e.preventDefault()
    const { id, name, category_id, price, price_half, price_quarter, veg, description, image_url } = editing
    const ok = await run(
      () => menuApi.updateDish(id, { name: name.trim(), category_id, price, veg, description: description?.trim() || null,
        price_half: optPrice(price_half), price_quarter: optPrice(price_quarter), image_url: image_url || null }),
      'Dish updated.',
    )
    if (ok) setEditing(null)
  }

  const renameCategory = async (c) => {
    const name = await promptDialog('Category name', c.name)
    if (name && name.trim() !== c.name) run(() => menuApi.updateCategory(c.id, { name: name.trim() }))
  }

  const loadSample = () =>
    run(() => menuApi.loadSample(), (r) => `Sample menu: ${r.dishes_created} dishes added, ${r.dishes_skipped} already there.`)

  // ---------- drag-and-drop order (saved at once; ↑ ↓ buttons do the same on touch screens) ----------
  const saveOrder = async (fn) => {
    setError('')
    try {
      await fn()
    } catch (err) {
      setError(errorMessage(err))
    }
    await load().catch(() => {}) // always show what the server saved
  }

  const moveCategory = (id, beforeId) => {
    const ids = categories.map((c) => c.id).filter((x) => x !== id)
    const at = beforeId ? ids.indexOf(beforeId) : ids.length
    ids.splice(at < 0 ? ids.length : at, 0, id)
    setCategories(ids.map((x) => categories.find((c) => c.id === x)))
    saveOrder(() => menuApi.reorderCategories(ids))
  }

  const moveDish = (id, categoryId, beforeId) => {
    const ids = dishes.filter((d) => d.category_id === categoryId && d.id !== id).map((d) => d.id)
    const at = beforeId ? ids.indexOf(beforeId) : ids.length
    ids.splice(at < 0 ? ids.length : at, 0, id)
    const moved = ids.map((x, i) => ({ ...dishes.find((d) => d.id === x), category_id: categoryId, sort_order: i }))
    setDishes([...dishes.filter((d) => !ids.includes(d.id)), ...moved])
    saveOrder(() => menuApi.reorderDishes(categoryId, ids))
  }

  const step = (list, item, delta) => {
    const i = list.findIndex((x) => x.id === item.id)
    const j = i + delta
    if (j < 0 || j >= list.length) return null
    // moving down = insert before the item after the next one
    return delta < 0 ? list[j].id : list[j + 1]?.id || null
  }

  const dropOn = (e, kind, target) => {
    e.preventDefault()
    e.stopPropagation()
    setDropTarget(null)
    if (!drag) return
    if (drag.type === 'cat' && kind === 'cat' && drag.id !== target.id) moveCategory(drag.id, target.id)
    if (drag.type === 'dish' && kind === 'dish' && drag.id !== target.id) moveDish(drag.id, target.category_id, target.id)
    if (drag.type === 'dish' && kind === 'cat') moveDish(drag.id, target.id, null) // dropped on a category: goes last
    setDrag(null)
  }
  const over = (e, key) => {
    if (!drag) return
    e.preventDefault()
    if (dropTarget !== key) setDropTarget(key)
  }

  const badge = (d) => (
    <span className={`badge ${d.available ? 'badge-on' : 'badge-stopped'}`}>{d.available ? 'available' : 'sold out'}</span>
  )

  return (
    <>
      <h1>Menu <small className="muted-text">· {dishes.length} dishes</small></h1>
      {!isManager && <p className="muted-text">The menu is edited by the restaurant manager.{canSoldOut && ' You can mark dishes sold out.'}</p>}
      {isManager && (
        <div className="card">
          <form className="inline-form" onSubmit={addCategory}>
            <label className="field-inline"><span className="field-label">New category</span><input placeholder="e.g. Starters" value={catName} onChange={(e) => setCatName(e.target.value)} required maxLength={80} /></label>
            <button disabled={busy}>Add category</button>
            <button type="button" className="link-btn" disabled={busy} onClick={loadSample}>Load sample menu (5 dishes)</button>
          </form>
          <form className="form-grid" style={{ marginTop: 16 }} onSubmit={addDish}>
            <label className="field-inline"><span className="field-label">Dish name</span><input placeholder="e.g. Paneer tikka" value={dish.name} onChange={(e) => setDish({ ...dish, name: e.target.value })} required maxLength={120} /></label>
            <label className="field-inline"><span className="field-label">Category</span><select value={dish.category_id} onChange={(e) => setDish({ ...dish, category_id: e.target.value })} required>
              <option value="">{categories.length ? 'Choose…' : 'Add a category first'}</option>
              {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select></label>
            <label className="field-inline"><span className="field-label">Price ₹</span><input placeholder="0.00" inputMode="decimal" pattern="\d+(\.\d{1,2})?" title="Rupees, up to 2 decimals"
       value={dish.price} onChange={(e) => setDish({ ...dish, price: e.target.value })} required /></label>
            <label className="field-inline"><span className="field-label">Half ₹ · optional</span><input inputMode="decimal" pattern="\d+(\.\d{1,2})?" title="Leave empty if not sold as half"
       value={dish.price_half} onChange={(e) => setDish({ ...dish, price_half: e.target.value })} /></label>
            <label className="field-inline"><span className="field-label">Quarter ₹ · optional</span><input inputMode="decimal" pattern="\d+(\.\d{1,2})?" title="Leave empty if not sold as quarter"
       value={dish.price_quarter} onChange={(e) => setDish({ ...dish, price_quarter: e.target.value })} /></label>
            <label className="field-inline field-wide"><span className="field-label">Description · optional</span><input placeholder="One line guests see" value={dish.description} maxLength={300}
       onChange={(e) => setDish({ ...dish, description: e.target.value })} /></label>
            <label className="switch">
              <input type="checkbox" checked={dish.veg} onChange={(e) => setDish({ ...dish, veg: e.target.checked })} /> Veg
            </label>
            <div className="full"><ImageField value={dish.image_url} onChange={(image_url) => setDish({ ...dish, image_url })} /></div>
            <button disabled={busy || !categories.length}>Add dish</button>
          </form>
        </div>
      )}
      {error && <p className="error">{error}</p>}
      {info && <p className="ok">{info}</p>}

      {editing && (
        <form className="card form-grid" onSubmit={saveEdit}>
          <h3 className="full">Edit {editing.originalName}</h3>
          <label className="field-inline"><span className="field-label">Dish name</span><input value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} required maxLength={120} /></label>
          <label className="field-inline"><span className="field-label">Category</span><select value={editing.category_id} onChange={(e) => setEditing({ ...editing, category_id: e.target.value })}>
            {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select></label>
          <label className="field-inline"><span className="field-label">Price ₹</span><input inputMode="decimal" pattern="\d+(\.\d{1,2})?" value={editing.price}
            onChange={(e) => setEditing({ ...editing, price: e.target.value })} required /></label>
          <label className="field-inline"><span className="field-label">Half ₹ · optional</span><input inputMode="decimal" pattern="\d+(\.\d{1,2})?" value={editing.price_half || ''}
            placeholder="none" onChange={(e) => setEditing({ ...editing, price_half: e.target.value })} /></label>
          <label className="field-inline"><span className="field-label">Quarter ₹ · optional</span><input inputMode="decimal" pattern="\d+(\.\d{1,2})?" value={editing.price_quarter || ''}
            placeholder="none" onChange={(e) => setEditing({ ...editing, price_quarter: e.target.value })} /></label>
          <label className="field-inline field-wide"><span className="field-label">Description · optional</span><input placeholder="One line guests see" value={editing.description || ''} maxLength={300}
            onChange={(e) => setEditing({ ...editing, description: e.target.value })} /></label>
          <label className="switch">
            <input type="checkbox" checked={editing.veg} onChange={(e) => setEditing({ ...editing, veg: e.target.checked })} /> Veg
          </label>
          <div className="full"><ImageField value={editing.image_url || ''} onChange={(image_url) => setEditing({ ...editing, image_url })} /></div>
          <div className="full form-actions">
            <button disabled={busy}>Save</button>
            <button type="button" className="link-btn" onClick={() => setEditing(null)}>Cancel</button>
          </div>
        </form>
      )}

      {categories.length === 0 && <p className="muted-text">No menu yet. Add a category (for example Starters), then add dishes to it, or load the sample menu to see how it works.</p>}
      {isManager && categories.length > 1 && <p className="muted-text small">Drag ⠿ to reorder categories and dishes (or use ↑ ↓). Guests and staff see the same order.</p>}
      {categories.map((c) => {
        const items = dishes.filter((d) => d.category_id === c.id)
        const catUp = step(categories, c, -1)
        const catDown = step(categories, c, 1)
        return (
          <div className={`card ${dropTarget === `cat-${c.id}` ? 'drop-target' : ''} ${drag?.id === c.id ? 'dragging' : ''}`} key={c.id}
            onDragOver={(e) => over(e, `cat-${c.id}`)} onDragLeave={() => setDropTarget(null)} onDrop={(e) => dropOn(e, 'cat', c)}>
            <h3 style={{ marginTop: 0 }}>
              {isManager && (
                <span className="drag-handle" draggable title="Drag to reorder"
                  onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; setDrag({ type: 'cat', id: c.id }) }}
                  onDragEnd={() => { setDrag(null); setDropTarget(null) }}>⠿</span>
              )}
              {c.name} <small className="muted-text">· {items.length}</small>
              {isManager && <button className="link-btn" onClick={() => renameCategory(c)}>Rename</button>}
              {isManager && (
                <span className="order-btns">
                  <button className="link-btn" disabled={categories[0]?.id === c.id} onClick={() => moveCategory(c.id, catUp)} title="Move up">↑</button>
                  <button className="link-btn" disabled={categories.at(-1)?.id === c.id} onClick={() => moveCategory(c.id, catDown)} title="Move down">↓</button>
                </span>
              )}
            </h3>
            {items.length === 0 && <p className="muted-text small">No dishes in this category yet.{isManager && ' Drop a dish here to move it.'}</p>}
            <table className="dish-table">
              <tbody>
                {items.map((d) => (
                  <tr key={d.id} className={`${d.available ? '' : 'muted'} ${dropTarget === `dish-${d.id}` ? 'drop-row' : ''} ${drag?.id === d.id ? 'dragging' : ''}`}
                    onDragOver={(e) => over(e, `dish-${d.id}`)} onDrop={(e) => dropOn(e, 'dish', d)}>
                    {isManager && (
                      <td className="drag-cell">
                        <span className="drag-handle" draggable title="Drag to reorder or move to another category"
                          onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; setDrag({ type: 'dish', id: d.id }) }}
                          onDragEnd={() => { setDrag(null); setDropTarget(null) }}>⠿</span>
                      </td>
                    )}
                    <td className="thumb-cell">{d.image_url ? <img className="thumb" src={d.image_url} alt="" loading="lazy" /> : <span className="thumb empty" />}</td>
                    <td className="mark-cell"><span className={d.veg ? 'veg-mark' : 'nonveg-mark'} title={d.veg ? 'Veg' : 'Non-veg'} /></td>
                    <td className="name-cell">{d.name}{d.description && <div className="muted-text small">{d.description}</div>}</td>
                    {showPrices && <td className="price-cell">₹{d.price}{(d.price_half || d.price_quarter) && (
                      <div className="small muted-text">{d.price_half && `Half ₹${d.price_half}`}{d.price_half && d.price_quarter && ' · '}{d.price_quarter && `Qtr ₹${d.price_quarter}`}</div>)}</td>}
                    <td className="avail-cell">
                      {canSoldOut ? (
                        <label className="switch">
                          <input type="checkbox" checked={d.available} disabled={busy}
                            onChange={() => run(() => menuApi.setAvailability(d.id, !d.available))} />
                          {badge(d)}
                        </label>
                      ) : badge(d)}
                    </td>
                    {isManager && (
                      <td className="actions">
                        <button className="link-btn" disabled={items[0].id === d.id} onClick={() => moveDish(d.id, c.id, step(items, d, -1))} title="Move up">↑</button>
                        <button className="link-btn" disabled={items.at(-1).id === d.id} onClick={() => moveDish(d.id, c.id, step(items, d, 1))} title="Move down">↓</button>
                        <button className="link-btn" onClick={() => setEditing({ ...d, originalName: d.name })}>Edit</button>
                        <button className="link-btn" onClick={() => removeDish(d)}>Remove</button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      })}
    </>
  )
}
