import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { fmtWhen, inventoryApi, newKey } from '../api/services'
import { useAuth } from '../context/AuthContext'
import { promptDialog } from '../components/Dialog'
import { toast } from '../components/Toast'

const UNITS = { g: 'kg', ml: 'litre', pc: 'piece' }
const EMPTY = { name: '', base_unit: 'g', cost: '', reorder_level: '', opening_stock: '' }
const fmt = (qty, unit) => (unit === 'pc' ? `${qty} pc` : Math.abs(qty) >= 1000 ? `${(qty / 1000).toFixed(2)} ${UNITS[unit]}` : `${qty} ${unit}`)

// Blueprint §5.4 / §9: ingredients, recipes linking ingredients to dishes, and the stock ledger.
// Finalizing a bill on the POS deducts recipe quantities automatically.
export default function Inventory() {
  const { session } = useAuth()
  const isManager = session.role === 'manager'
  const [ings, setIngs] = useState([])
  const [recipes, setRecipes] = useState([])
  const [moves, setMoves] = useState([])
  const [form, setForm] = useState(EMPTY)
  const [entry, setEntry] = useState(null) // {ingredient, kind, quantity, cost, note}
  const [recipeEdit, setRecipeEdit] = useState(null) // {dish_id, dish_name, lines: [{ingredient_id, quantity}]}
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')

  const load = () =>
    Promise.all([
      inventoryApi.ingredients().then(setIngs),
      inventoryApi.recipes().then(setRecipes),
      inventoryApi.movements({ limit: 30 }).then(setMoves),
    ]).catch((err) => setError(errorMessage(err)))
  useEffect(() => { load() }, [])

  const run = async (fn, ok) => {
    setError('')
    setInfo('')
    try {
      const result = await fn()
      await load()
      if (ok) toast(typeof ok === 'function' ? ok(result) : ok)
      return true
    } catch (err) {
      setError(errorMessage(err))
      return false
    }
  }

  const addIngredient = async (e) => {
    e.preventDefault()
    const ok = await run(() => inventoryApi.createIngredient({
      name: form.name.trim(), base_unit: form.base_unit, cost: form.cost === '' ? null : form.cost,
      reorder_level: Number(form.reorder_level || 0), opening_stock: Number(form.opening_stock || 0),
    }), `${form.name} added.`)
    if (ok) setForm(EMPTY)
  }

  const saveEntry = async (e) => {
    e.preventDefault()
    const { ingredient, kind, quantity, cost, note, key } = entry
    const ok = await run(() => inventoryApi.stock(kind, {
      ingredient_id: ingredient.id, quantity: Number(quantity), note: note || null,
      cost: kind === 'purchase' && cost !== '' ? cost : null, idempotency_key: key,
    }), (r) => `${ingredient.name}: stock is now ${fmt(r.stock, r.base_unit)}.`)
    if (ok) setEntry(null)
  }

  const editCost = async (i) => {
    const cost = await promptDialog(`${i.name}: cost in ₹ per ${i.display_unit} (empty = unknown)`, i.cost ?? '')
    if (cost === null) return
    run(() => inventoryApi.updateIngredient(i.id, { cost: cost === '' ? null : cost }), 'Cost saved.')
  }
  const editReorder = async (i) => {
    const level = await promptDialog(`${i.name}: warn when stock falls to (in ${i.base_unit})`, i.reorder_level)
    if (level !== null && level !== '') run(() => inventoryApi.updateIngredient(i.id, { reorder_level: Number(level) }))
  }

  const saveRecipe = async (e) => {
    e.preventDefault()
    const lines = recipeEdit.lines.filter((l) => l.ingredient_id && Number(l.quantity) > 0)
      .map((l) => ({ ingredient_id: l.ingredient_id, quantity: Number(l.quantity) }))
    const ok = await run(() => inventoryApi.putRecipe(recipeEdit.dish_id, lines), `Recipe for ${recipeEdit.dish_name} saved.`)
    if (ok) setRecipeEdit(null)
  }

  const unitOf = (id) => ings.find((i) => i.id === id)?.base_unit || ''

  return (
    <>
      <h1>Inventory & recipes</h1>
      {error && <p className="error">{error}</p>}
      {info && <p className="ok">{info}</p>}
      {isManager && (
        <form className="card form-grid" onSubmit={addIngredient}>
          <label className="field-inline"><span className="field-label">Ingredient</span><input placeholder="e.g. Paneer" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required maxLength={80} /></label>
          <label className="field-inline"><span className="field-label">Unit</span><select value={form.base_unit} onChange={(e) => setForm({ ...form, base_unit: e.target.value })}>
            <option value="g">grams (cost per kg)</option>
            <option value="ml">ml (cost per litre)</option>
            <option value="pc">pieces (cost per piece)</option>
          </select></label>
          <label className="field-inline"><span className="field-label">Cost ₹</span><input placeholder={`₹ per ${UNITS[form.base_unit]}`} inputMode="decimal" className="w-sm" value={form.cost}
            onChange={(e) => setForm({ ...form, cost: e.target.value })} /></label>
          <label className="field-inline"><span className="field-label">Opening stock</span><input placeholder={`in ${form.base_unit}`} type="number" min={0} className="w-lg" value={form.opening_stock}
            onChange={(e) => setForm({ ...form, opening_stock: e.target.value })} /></label>
          <label className="field-inline"><span className="field-label">Low-stock alert at</span><input placeholder={`in ${form.base_unit}`} type="number" min={0} className="w-lg" value={form.reorder_level}
            onChange={(e) => setForm({ ...form, reorder_level: e.target.value })} /></label>
          <button>Add ingredient</button>
          <button type="button" className="link-btn" onClick={() => run(inventoryApi.loadSample,
            (r) => `Sample: ${r.ingredients_created} ingredients and ${r.recipes_created} recipes added. Load the sample menu first if no recipes were added.`)}>
            Load sample ingredients + recipes
          </button>
        </form>
      )}

      {entry && (
        <form className="card inline-form" onSubmit={saveEntry}>
          <h3 className="full">{{ purchase: 'Purchase', waste: 'Waste', count: 'Stock count' }[entry.kind]}: {entry.ingredient.name}</h3>
          <input aria-label="Quantity" type="number" min={entry.kind === 'count' ? 0 : 1} required autoFocus className="w-lg"
            placeholder={entry.kind === 'count' ? `counted (${entry.ingredient.base_unit})` : `quantity (${entry.ingredient.base_unit})`}
            value={entry.quantity} onChange={(e) => setEntry({ ...entry, quantity: e.target.value })} />
          {entry.kind === 'purchase' && (
            <input aria-label="New cost per unit, optional" placeholder={`new ₹ per ${entry.ingredient.display_unit} (optional)`} inputMode="decimal" value={entry.cost}
              onChange={(e) => setEntry({ ...entry, cost: e.target.value })} />
          )}
          <input aria-label="Note" placeholder="note" maxLength={200} value={entry.note} onChange={(e) => setEntry({ ...entry, note: e.target.value })} />
          <button>Save</button>
          <button type="button" className="link-btn" onClick={() => setEntry(null)}>Cancel</button>
        </form>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Stock</h3>
        {ings.length === 0 ? <p className="muted-text">No ingredients yet. Add the ingredients you buy above, so stock goes down automatically with every bill.</p> : (
          <table>
            <thead><tr><th>Ingredient</th><th>In stock</th><th>Low at</th><th>Cost</th>{isManager && <th />}</tr></thead>
            <tbody>
              {ings.map((i) => (
                <tr key={i.id}>
                  <td>{i.name}</td>
                  <td className={i.stock < 0 ? 'error' : ''}>
                    <strong>{fmt(i.stock, i.base_unit)}</strong>{' '}
                    {i.stock < 0 ? <span className="badge badge-stopped">negative: recount</span>
                      : i.low_stock && <span className="badge badge-warn">low</span>}
                  </td>
                  <td>{isManager ? <button className="link-btn" onClick={() => editReorder(i)}>{fmt(i.reorder_level, i.base_unit)}</button> : fmt(i.reorder_level, i.base_unit)}</td>
                  <td>{isManager ? <button className="link-btn" onClick={() => editCost(i)}>{i.cost ? `₹${i.cost}/${i.display_unit}` : 'set cost'}</button>
                    : i.cost ? `₹${i.cost}/${i.display_unit}` : '—'}</td>
                  {isManager && (
                    <td className="actions">
                      {['purchase', 'waste', 'count'].map((kind) => (
                        <button key={kind} className="link-btn"
                          onClick={() => setEntry({ ingredient: i, kind, quantity: '', cost: '', note: '', key: newKey() })}>
                          {{ purchase: '+ Purchase', waste: '− Waste', count: 'Count' }[kind]}
                        </button>
                      ))}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {recipeEdit && (
        <form className="card" onSubmit={saveRecipe}>
          <h3 style={{ marginTop: 0 }}>Recipe per serving: {recipeEdit.dish_name}</h3>
          {recipeEdit.lines.map((l, idx) => (
            <div className="inline-form" key={idx} style={{ marginBottom: 6 }}>
              <select aria-label="Ingredient" value={l.ingredient_id} onChange={(e) => setRecipeEdit({ ...recipeEdit, lines: recipeEdit.lines.map((x, j) => (j === idx ? { ...x, ingredient_id: e.target.value } : x)) })}>
                <option value="">Ingredient…</option>
                {ings.map((i) => <option key={i.id} value={i.id}>{i.name} ({i.base_unit})</option>)}
              </select>
              <input aria-label="Quantity per serving" type="number" min={1} className="w-sm" value={l.quantity}
                onChange={(e) => setRecipeEdit({ ...recipeEdit, lines: recipeEdit.lines.map((x, j) => (j === idx ? { ...x, quantity: e.target.value } : x)) })} />
              <span className="muted-text">{unitOf(l.ingredient_id)}</span>
              <button type="button" className="link-btn" onClick={() => setRecipeEdit({ ...recipeEdit, lines: recipeEdit.lines.filter((_, j) => j !== idx) })}>remove</button>
            </div>
          ))}
          <div className="actions">
            <button type="button" className="link-btn" onClick={() => setRecipeEdit({ ...recipeEdit, lines: [...recipeEdit.lines, { ingredient_id: '', quantity: '' }] })}>+ ingredient</button>
            <button>Save recipe</button>
            <button type="button" className="link-btn" onClick={() => setRecipeEdit(null)}>Cancel</button>
          </div>
        </form>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Recipes <small className="muted-text">· deducted from stock when a bill is completed</small></h3>
        {recipes.length === 0 ? <p className="muted-text">No dishes on the menu yet.</p> : (
          <table>
            <thead><tr><th>Dish</th><th>Per serving</th><th>Food cost</th>{isManager && <th />}</tr></thead>
            <tbody>
              {recipes.map((r) => (
                <tr key={r.dish_id}>
                  <td>{r.dish_name}</td>
                  <td className="small">{r.lines.length ? r.lines.map((l) => `${l.ingredient_name} ${l.quantity} ${l.base_unit}`).join(', ') : <span className="muted-text">no recipe: sales of this dish deduct nothing</span>}</td>
                  <td>{r.cost_per_serving ? `₹${r.cost_per_serving}` : <span className="muted-text small">cost incomplete</span>}</td>
                  {isManager && (
                    <td><button className="link-btn" onClick={() => setRecipeEdit({
                      dish_id: r.dish_id, dish_name: r.dish_name,
                      lines: r.lines.length ? r.lines.map((l) => ({ ingredient_id: l.ingredient_id, quantity: l.quantity })) : [{ ingredient_id: '', quantity: '' }],
                    })}>Edit recipe</button></td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Stock ledger <small className="muted-text">· latest 30, never edited</small></h3>
        {moves.length === 0 ? <p className="muted-text">No stock movements yet. Purchases, waste, counts and sales will be listed here.</p> : (
          <table>
            <thead><tr><th>When</th><th>Ingredient</th><th>Change</th><th>Reason</th><th>Note</th></tr></thead>
            <tbody>
              {moves.map((m) => (
                <tr key={m.id}>
                  <td>{fmtWhen(m.created_at)}</td>
                  <td>{m.ingredient_name}</td>
                  <td className={m.change_qty < 0 ? 'error' : 'ok'}>{m.change_qty > 0 ? '+' : ''}{m.change_qty} {m.base_unit}</td>
                  <td>{m.reason}</td>
                  <td className="small">{m.note || (m.ref_bill_id ? 'bill' : '')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  )
}
