import { useEffect, useState } from 'react'
import { errorMessage } from '../../api/client'
import { adminApi, fmtWhen } from '../../api/services'
import { askPurge, askStatus, askSubscription, blankToNull, OWNER, OwnerFields, Paid, PurgeActions, SETTLEMENT, SettlementFields, Status } from './shared'
import { confirmDialog, promptDialog } from '../../components/Dialog'
import { toast } from '../../components/Toast'
import Loading from '../../components/Loading'

const OUTLET = { name: '', slug: '', phone: '', address: '', provision_now: true }

// Same rule as the server: `Demo Hospitality` -> `demo_hospitality_master` (a taken ID gets a number added).
const masterId = (chain) => `${chain.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 60) || 'chain'}_master`

// The master owner's sign-in, shown ONCE (right after creating the chain or generating a new password).
function MasterCredentialsCard({ creds, onDismiss }) {
  const text = `Master ID: ${creds.login_id}\nUsername (at any outlet): ${creds.username}\nPassword: ${creds.password}`
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); toast('Copied.') } catch { toast('Copy failed: select the text instead.') }
  }
  return (
    <div className="card warn" role="status">
      <h3 style={{ marginTop: 0 }}>Master owner sign-in: save it now</h3>
      <p className="small">This password is shown only this once. Hand it to the master owner; they sign in with the master ID alone, or with the username at any outlet's code.</p>
      <dl className="cred-list">
        <div><dt>Master ID</dt><dd><code>{creds.login_id}</code></dd></div>
        <div><dt>Username</dt><dd><code>{creds.username}</code></dd></div>
        <div><dt>Password</dt><dd><code>{creds.password}</code></dd></div>
      </dl>
      <div className="form-actions"><button type="button" onClick={copy}>Copy all</button><button type="button" className="link-btn" onClick={onDismiss}>I have saved it</button></div>
    </div>
  )
}

// Enterprise chains: chain name -> outlets (now or later) -> versioned re-link / merge -> outlet governance (no financials: those are the chain owner's).
export default function Chains() {
  const [chains, setChains] = useState([])
  const [openId, setOpenId] = useState(null)
  const [creating, setCreating] = useState(false)
  const [creds, setCreds] = useState(null)
  const [error, setError] = useState('')

  const load = () => adminApi.chains().then(setChains).catch((err) => setError(errorMessage(err)))
  useEffect(() => { load() }, [])

  if (creating) return <NewChain onDone={(c) => { setCreating(false); load(); if (c) { setOpenId(c.id); setCreds(c.master_credentials || null) } }} />
  if (openId) return (
    <>
      {creds && <MasterCredentialsCard creds={creds} onDismiss={() => setCreds(null)} />}
      <ChainProfile id={openId} chains={chains} onBack={() => { setOpenId(null); setCreds(null); load() }} />
    </>
  )
  return (
    <>
      {error && <p className="error">{error}</p>}
      <button onClick={() => setCreating(true)}>+ New enterprise chain</button>
      <div className="card">
        {chains.length === 0 ? <p className="muted-text">No chains yet. Create one for a brand with several outlets.</p> : (
          <table>
            <thead><tr><th>Chain</th><th>Outlets</th><th>Pending</th><th>Version</th><th>Chain owner</th><th>Status</th><th /></tr></thead>
            <tbody>
              {chains.map((c) => (
                <tr key={c.id}>
                  <td><button className="link-btn" onClick={() => setOpenId(c.id)}><strong>{c.name}</strong></button>{c.legal_name && <div className="small muted-text">{c.legal_name}</div>}</td>
                  <td>{c.active_outlets}/{c.outlets} live</td>
                  <td>{c.pending_outlets || '—'}</td>
                  <td>v{c.version}</td>
                  <td>{c.owner_name || <span className="muted-text">—</span>}</td>
                  <td><Status active={c.active} /></td>
                  <td><button className="link-btn" onClick={() => setOpenId(c.id)}>Open</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  )
}

function OutletRows({ outlets, setOutlets }) {
  const set = (i, k, v) => setOutlets(outlets.map((o, j) => (j === i ? { ...o, [k]: v } : o)))
  return (
    <>
      {outlets.map((o, i) => (
        <div key={i} className="inline-form outlet-row">
          <label className="field-inline"><span className="field-label">Outlet name</span><input value={o.name} onChange={(e) => set(i, 'name', e.target.value)} required /></label>
          <label className="field-inline"><span className="field-label">Restaurant code</span><input placeholder="e.g. spice-koramangala" value={o.slug} onChange={(e) => set(i, 'slug', e.target.value)} required pattern="[a-z0-9]+(-[a-z0-9]+)*" /></label>
          <label className="field-inline"><span className="field-label">Address · optional</span><input value={o.address} onChange={(e) => set(i, 'address', e.target.value)} /></label>
          <select aria-label="Open now or later" value={o.provision_now ? 'now' : 'later'} onChange={(e) => set(i, 'provision_now', e.target.value === 'now')}>
            <option value="now">Go live now</option>
            <option value="later">Save for later</option>
          </select>
          <button type="button" className="link-btn" onClick={() => setOutlets(outlets.filter((_, j) => j !== i))}>Remove</button>
        </div>
      ))}
      <button type="button" className="link-btn" onClick={() => setOutlets([...outlets, { ...OUTLET }])}>+ Add outlet</button>
    </>
  )
}

const SUB_OWNER = { ...OWNER, region: '', outlet_slugs: [] }

function SubOwnerRows({ subs, setSubs, outlets }) {
  const set = (i, patch) => setSubs(subs.map((s, j) => (j === i ? { ...s, ...patch } : s)))
  const named = outlets.filter((o) => o.slug)
  const takenBy = (slug, i) => subs.findIndex((s, j) => j !== i && s.outlet_slugs.includes(slug))
  return (
    <>
      {subs.map((s, i) => (
        <fieldset key={i} className="plain-fieldset sub-owner-row">
          <OwnerFields value={s} onChange={(v) => set(i, v)} title={`Sub-owner ${i + 1}`} />
          <label className="field-inline"><span className="field-label">Region · optional</span><input placeholder="e.g. South Bengaluru" value={s.region} onChange={(e) => set(i, { region: e.target.value })} maxLength={80} /></label>
          <div className="check-grid" role="group" aria-label={`Outlets of sub-owner ${i + 1}`}>
            {named.length === 0 && <span className="small muted-text">Add outlets above to assign them.</span>}
            {named.map((o) => {
              const other = takenBy(o.slug, i)
              return (
                <label key={o.slug} className="check-inline">
                  <input type="checkbox" checked={s.outlet_slugs.includes(o.slug)} disabled={other >= 0}
                    onChange={(e) => set(i, { outlet_slugs: e.target.checked ? [...s.outlet_slugs, o.slug] : s.outlet_slugs.filter((x) => x !== o.slug) })} />
                  {o.name || o.slug}{other >= 0 && <span className="small muted-text"> · sub-owner {other + 1}</span>}
                </label>
              )
            })}
          </div>
          <button type="button" className="link-btn" onClick={() => setSubs(subs.filter((_, j) => j !== i))}>Remove sub-owner</button>
        </fieldset>
      ))}
      <button type="button" className="link-btn" onClick={() => setSubs([...subs, { ...SUB_OWNER, outlet_slugs: [] }])}>+ Add sub-owner</button>
    </>
  )
}

function Ownership({ chainId, onChanged }) {
  // Allocation matrix: every outlet answers to the master owner, or to one sub-owner who sees only their outlets.
  const [o, setO] = useState(null)
  const [draft, setDraft] = useState({})
  const [adding, setAdding] = useState(null)
  const [fresh, setFresh] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const load = () => adminApi.ownership(chainId).then((x) => { setO(x); setDraft({}); setError('') }).catch((err) => setError(errorMessage(err)))
  useEffect(() => { load() }, [chainId])

  const run = async (fn, done) => {
    setBusy(true)
    setError('')
    try {
      const x = await fn()
      setO(x)
      setDraft({})
      if (done) toast(done)
      onChanged?.()
      return true
    } catch (err) {
      setError(errorMessage(err))
      return false
    } finally {
      setBusy(false)
    }
  }
  if (!o) return error ? <p className="error">{error}</p> : <Loading label="Getting the owners" />

  const label = (s) => `${s.region || s.name} · ${s.username}`
  const changed = Object.entries(draft).filter(([id, v]) => (o.outlets.find((x) => x.id === id)?.sub_owner_id || '') !== v)
  const save = () => run(() => adminApi.assignOutlets(chainId, changed.map(([id, v]) => ({
    outlet_id: id, pending: !!o.outlets.find((x) => x.id === id)?.pending, sub_owner_id: v || null,
  }))), 'Outlet owners saved. Access moved at once.')

  return (
    <div className="card">
      {fresh && <MasterCredentialsCard creds={fresh} onDismiss={() => setFresh(null)} />}
      <h3 style={{ marginTop: 0 }}>Ownership</h3>
      <p className="small">
        Master owner: <strong>{o.master?.name || '—'}</strong>
        {o.master?.login_id && <> · master ID <code>{o.master.login_id}</code></>}{o.master?.username && <> · username <code>{o.master.username}</code></>}
        <span className="muted-text"> · sees every outlet. Sub-owners see only the outlets they answer for.</span>
        {' '}<button type="button" className="link-btn" disabled={busy} onClick={async () => {
          if (!await confirmDialog('Generate a new password for the master owner? Their current password stops working and they are signed out everywhere.', { confirmLabel: 'Generate' })) return
          setBusy(true)
          try { setFresh(await adminApi.resetMasterPassword(chainId)) } catch (err) { setError(errorMessage(err)) } finally { setBusy(false) }
        }}>Generate new password</button>
      </p>
      {error && <p className="error">{error}</p>}

      <table>
        <thead><tr><th>Sub-owner</th><th>Region</th><th>Sign-in name</th><th>Outlets</th><th /></tr></thead>
        <tbody>
          {o.sub_owners.length === 0 && <tr><td colSpan={5} className="muted-text">No sub-owners: the master owner runs every outlet.</td></tr>}
          {o.sub_owners.map((s) => (
            <tr key={s.id}>
              <td>{s.name}</td>
              <td>{s.region || <span className="muted-text">—</span>}</td>
              <td><code>{s.username}</code></td>
              <td>{s.restaurant_ids.length}{s.pending_ids.length > 0 && <span className="muted-text"> + {s.pending_ids.length} pending</span>}</td>
              <td className="actions">
                <button className="link-btn" onClick={async () => {
                  const region = await promptDialog(`Region of ${s.name}`, s.region || '')
                  if (region !== null) run(() => adminApi.updateSubOwner(chainId, s.id, { region: region || null }), 'Region saved.')
                }}>Rename region</button>
                <button className="link-btn danger" onClick={async () => {
                  if (await confirmDialog(`Remove ${s.name} as sub-owner? Their outlets go back to the master owner and their owner access ends now.`, { confirmLabel: 'Remove', danger: true })) {
                    run(() => adminApi.removeSubOwner(chainId, s.id), `${s.name} removed.`)
                  }
                }}>Remove</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {adding ? (
        <form className="sub-owner-row" onSubmit={async (e) => {
          e.preventDefault()
          if (await run(() => adminApi.addSubOwner(chainId, { owner: blankToNull({ name: adding.name, username: adding.username, email: adding.email, password: adding.password }), region: adding.region || null }), 'Sub-owner added. Assign their outlets below.')) setAdding(null)
        }}>
          <OwnerFields value={adding} onChange={(v) => setAdding({ ...adding, ...v })} title="New sub-owner" />
          <label className="field-inline"><span className="field-label">Region · optional</span><input placeholder="e.g. Dubai" value={adding.region} onChange={(e) => setAdding({ ...adding, region: e.target.value })} maxLength={80} /></label>
          <div className="form-actions"><button disabled={busy}>Add sub-owner</button><button type="button" className="link-btn" onClick={() => setAdding(null)}>Cancel</button></div>
        </form>
      ) : <button className="link-btn" onClick={() => setAdding({ ...SUB_OWNER })}>+ Add sub-owner</button>}

      <h4 style={{ marginTop: 'var(--space-6)' }}>Who each outlet answers to</h4>
      <table>
        <thead><tr><th>Outlet</th><th>Answers to</th></tr></thead>
        <tbody>
          {o.outlets.map((x) => (
            <tr key={x.id} className={x.pending ? 'muted' : ''}>
              <td>{x.name} <code className="small">{x.slug}</code>{x.pending && <span className="badge"> not open yet</span>}</td>
              <td>
                <select aria-label={`Owner of ${x.name}`} value={draft[x.id] ?? (x.sub_owner_id || '')} onChange={(e) => setDraft({ ...draft, [x.id]: e.target.value })}>
                  <option value="">Master owner only</option>
                  {o.sub_owners.map((s) => <option key={s.id} value={s.id}>{label(s)}</option>)}
                </select>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="form-actions">
        <button disabled={busy || changed.length === 0} onClick={save}>{changed.length ? `Save ${changed.length} change${changed.length === 1 ? '' : 's'}` : 'No changes'}</button>
        {changed.length > 0 && <button className="link-btn" onClick={() => setDraft({})}>Undo changes</button>}
      </div>
    </div>
  )
}

function NewChain({ onDone }) {
  const [step, setStep] = useState(1)
  const [name, setName] = useState('')
  const [masterName, setMasterName] = useState('')
  const [settle, setSettle] = useState(SETTLEMENT)
  const [outlets, setOutlets] = useState([{ ...OUTLET }])
  const [subs, setSubs] = useState([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    if (step === 1) return setStep(2)
    setBusy(true)
    setError('')
    try {
      const sub_owners = subs.map((s) => ({ owner: blankToNull({ name: s.name, username: s.username, email: s.email, password: s.password }), region: s.region || null, outlet_slugs: s.outlet_slugs.filter((x) => outlets.some((o) => o.slug === x)) }))
      const c = await adminApi.createChain({ name, ...blankToNull(settle), owner: { name: masterName.trim() || null }, outlets: outlets.map(blankToNull), sub_owners })
      onDone(c)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="card" onSubmit={submit}>
      <h3 style={{ marginTop: 0 }}>New enterprise chain <small className="muted-text">· step {step} of 2</small></h3>
      {step === 1 ? (
        <>
          <label className="field-inline"><span className="field-label">Master chain name</span><input placeholder="e.g. Spice Garden" value={name} onChange={(e) => setName(e.target.value)} required style={{ fontSize: '1.2em', width: '100%', marginBottom: 8 }} /></label>
          <fieldset className="plain-fieldset">
            <legend>Master owner (sees every outlet)</legend>
            <label className="field-inline"><span className="field-label">Name · optional</span><input value={masterName} onChange={(e) => setMasterName(e.target.value)} placeholder={name ? `${name} master owner` : 'e.g. Anita Rao'} /></label>
            <p className="small muted-text">Sign-in is created for you: master ID <code>{masterId(name || 'chain name')}</code>, username <code>owner</code> at every outlet, and a generated password shown once after you create the chain.</p>
          </fieldset>
          <SettlementFields value={settle} onChange={setSettle} />
          <button>Next: outlets</button> <button type="button" className="link-btn" onClick={() => onDone(null)}>Cancel</button>
        </>
      ) : (
        <>
          <p className="small muted-text">Add outlets now, or mark them “Save for later” to provision them when they are ready. You can also create the chain with no outlets.</p>
          <OutletRows outlets={outlets} setOutlets={setOutlets} />
          <h4>Sub-owners · optional</h4>
          <p className="small muted-text">A sub-owner (for a region or a single outlet) sees only the outlets ticked here. You can change this any time from the chain page.</p>
          <SubOwnerRows subs={subs} setSubs={setSubs} outlets={outlets} />
          <div style={{ marginTop: 12 }}>
            <button type="button" className="link-btn" onClick={() => setStep(1)}>← Back</button>{' '}
            <button disabled={busy}>{busy ? 'Creating…' : `Create ${name}`}</button>
          </div>
        </>
      )}
      {error && <p className="error">{error}</p>}
    </form>
  )
}

function ChainProfile({ id, chains, onBack }) {
  const [c, setC] = useState(null)
  const [independents, setIndependents] = useState([])
  const [outlet, setOutlet] = useState({ ...OUTLET })
  const [relinkId, setRelinkId] = useState('')
  const [mergeId, setMergeId] = useState('')
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')

  const load = () => adminApi.chain(id).then(setC).catch((err) => setError(errorMessage(err)))
  useEffect(() => {
    load()
    adminApi.independents().then(setIndependents).catch(() => {})
  }, [id])

  const run = async (fn, done) => {
    setError('')
    setInfo('')
    try {
      const r = await fn()
      if (r && r.id === id) setC(r)
      else load()
      if (done) toast(done)
    } catch (err) {
      setError(errorMessage(err))
    }
  }
  if (!c) return error ? <p className="error">{error}</p> : <Loading label="Getting the chain" lines={4} />

  const otherChains = chains.filter((x) => x.id !== id)
  const editSettlement = async () => {
    const upi = await promptDialog('Settlement UPI', c.settlement_upi || '')
    if (upi === null) return
    const email = await promptDialog('Billing email', c.billing_email || '')
    if (email === null) return
    run(() => adminApi.updateChain(id, { settlement_upi: upi || null, billing_email: email || null }), 'Settlement saved.')
  }

  return (
    <>
      <button className="link-btn" onClick={onBack}>← All chains</button>
      <h2>{c.name} <small className="muted-text">v{c.version}</small> <Status active={c.active} /></h2>
      <p className="small">
        Master owner: <strong>{c.owner_name || '—'}</strong>{c.owner_username && ` (${c.owner_username})`}
        {' · '}{c.legal_name || 'no legal name'}{c.gstin && ` · GSTIN ${c.gstin}`}{c.settlement_upi && ` · UPI ${c.settlement_upi}`}
        {' '}<button className="link-btn" onClick={editSettlement}>Edit settlement</button>
        {' '}<button className={c.active ? 'link-btn danger' : 'link-btn'} onClick={async () => { const b = await askStatus(c); if (b) run(() => adminApi.updateChain(id, b)) }}>{c.active ? 'Force-stop chain' : 'Activate chain'}</button>
        {!c.active && <>{' '}<PurgeActions exportUrl={adminApi.chainExportUrl(id)} onPurge={async () => {
          const confirm = await askPurge(`the whole chain ${c.name} (${c.outlet_list.length} outlets)`, c.name)
          if (confirm === null) return
          try {
            await adminApi.purgeChain(id, confirm)
            toast(`${c.name} was deleted permanently.`)
            onBack()
          } catch (err) {
            setError(errorMessage(err))
          }
        }} /></>}
      </p>
      {error && <p className="error">{error}</p>}
      {info && <p className="ok">{info}</p>}

      <Governance key={[...c.outlet_list.map((r) => `${r.id}${r.active}${r.paid_until}`), c.pending_list.length].join()} chainId={id} />
      <Ownership key={[...c.outlet_list.map((r) => r.id), ...c.pending_list.map((p) => p.id)].join()} chainId={id} onChanged={load} />

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Outlets</h3>
        <table>
          <thead><tr><th>Outlet</th><th>Subscription</th><th>Status</th><th /></tr></thead>
          <tbody>
            {c.outlet_list.map((r) => (
              <tr key={r.id}>
                <td>{r.name}<div className="small"><code>{r.slug}</code>{r.address && ` · ${r.address}`}</div></td>
                <td>{r.subscription_plan || '—'}<Paid until={r.paid_until} /></td>
                <td><Status active={r.active} /></td>
                <td className="actions">
                  <button className={r.active ? 'danger' : ''} onClick={async () => { const b = await askStatus(r); if (b) run(() => adminApi.updateRestaurant(r.id, b)) }}>{r.active ? 'Force-stop' : 'Activate'}</button>
                  <button className="link-btn" onClick={async () => { const b = await askSubscription(r); if (b) run(() => adminApi.updateRestaurant(r.id, b)) }}>Subscription</button>
                  {!r.active && <PurgeActions exportUrl={adminApi.restaurantExportUrl(r.id)} onPurge={async () => {
                    const confirm = await askPurge(`outlet ${r.name}`, r.slug)
                    if (confirm !== null) run(() => adminApi.purgeRestaurant(r.id, confirm), `${r.name} was deleted permanently.`)
                  }} />}
                </td>
              </tr>
            ))}
            {c.pending_list.map((po) => (
              <tr key={po.id} className="muted">
                <td>{po.name}<div className="small"><code>{po.slug}</code>{po.note && ` · ${po.note}`}</div></td>
                <td>—</td>
                <td><span className="badge">pending</span></td>
                <td className="actions">
                  <button onClick={() => run(() => adminApi.provisionPending(id, po.id), `${po.name} is live.`)}>Go live</button>
                  <button className="link-btn" onClick={async () => await confirmDialog(`Remove pending outlet ${po.name}?`) && run(() => adminApi.dropPending(id, po.id))}>Remove</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <form className="inline-form" style={{ marginTop: 8 }} onSubmit={(e) => { e.preventDefault(); run(() => adminApi.addOutlet(id, blankToNull(outlet)), 'Outlet added.').then(() => setOutlet({ ...OUTLET })) }}>
          <label className="field-inline"><span className="field-label">New outlet name</span><input value={outlet.name} onChange={(e) => setOutlet({ ...outlet, name: e.target.value })} required /></label>
          <label className="field-inline"><span className="field-label">Restaurant code</span><input value={outlet.slug} onChange={(e) => setOutlet({ ...outlet, slug: e.target.value })} required pattern="[a-z0-9]+(-[a-z0-9]+)*" /></label>
          <label className="field-inline"><span className="field-label">Address · optional</span><input value={outlet.address} onChange={(e) => setOutlet({ ...outlet, address: e.target.value })} /></label>
          <select aria-label="Open now or later" value={outlet.provision_now ? 'now' : 'later'} onChange={(e) => setOutlet({ ...outlet, provision_now: e.target.value === 'now' })}>
            <option value="now">Go live now</option><option value="later">Save for later</option>
          </select>
          <button>Add outlet</button>
        </form>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Chain version <small className="muted-text">· v{c.version}</small></h3>
        <p className="small muted-text">Re-linking and merging move restaurants into this chain with all their menus, bills, staff and customers. Nothing is deleted: the old entity is archived with its history.</p>
        <div className="inline-form">
          <select aria-label="Relink to chain" value={relinkId} onChange={(e) => setRelinkId(e.target.value)}>
            <option value="">Link an existing restaurant…</option>
            <optgroup label="Independent venues">{independents.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</optgroup>
          </select>
          <button disabled={!relinkId} onClick={async () => await confirmDialog('Link this restaurant into the chain? The chain owner gets access to it.') && run(() => adminApi.relink(id, relinkId), 'Linked.').then(() => { setRelinkId(''); adminApi.independents().then(setIndependents) })}>Link in</button>
          <select aria-label="Merge into chain" value={mergeId} onChange={(e) => setMergeId(e.target.value)}>
            <option value="">Merge another chain…</option>
            {otherChains.map((x) => <option key={x.id} value={x.id}>{x.name} ({x.outlets} outlets)</option>)}
          </select>
          <button disabled={!mergeId} onClick={async () => await confirmDialog(`Merge ${otherChains.find((x) => x.id === mergeId)?.name} into ${c.name}? Its outlets move here and it is archived.`) && run(() => adminApi.merge(id, mergeId), 'Merged.').then(() => setMergeId(''))}>Merge in</button>
        </div>
        <table style={{ marginTop: 8 }}>
          <thead><tr><th>Version</th><th>When</th><th>Change</th><th>Outlets after</th></tr></thead>
          <tbody>
            {c.versions.map((v) => (
              <tr key={v.version}>
                <td>v{v.version}</td>
                <td className="small">{fmtWhen(v.created_at)}</td>
                <td>{v.summary}</td>
                <td className="small">{v.snapshot.outlets.map((o) => o.name).join(', ') || '—'}{v.snapshot.pending.length > 0 && <span className="muted-text"> + {v.snapshot.pending.length} pending</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

function Governance({ chainId }) {
  // Governance only: status, subscription, logins, last sale. Sales and profit belong to the chain owner.
  const [g, setG] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    adminApi.governance(chainId).then((x) => { setG(x); setError('') }).catch((err) => setError(errorMessage(err)))
  }, [chainId])
  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>Outlet governance{' '}
        {g && <small className="muted-text">· {g.outlets} outlet{g.outlets === 1 ? '' : 's'}, {g.stopped} stopped, {g.overdue} overdue</small>}
      </h3>
      <p className="small muted-text">Status and subscriptions only. Sales and profit are on the chain owner's dashboard.</p>
      {error && <p className="error">{error}</p>}
      {!g && !error && <Loading label="Loading outlets" />}
      {g && (
        <table>
          <thead><tr><th>Outlet</th><th>Status</th><th>Subscription</th><th>Staff logins</th><th>Last sale</th></tr></thead>
          <tbody>
            {g.rows.map((r, i) => (
              <tr key={r.restaurant_id || `p${i}`} className={r.status === 'pending' ? 'muted' : ''}>
                <td>{r.name} <code className="small">{r.slug}</code></td>
                <td>
                  <span className={`badge ${r.status === 'active' ? 'badge-on' : r.status === 'pending' ? '' : 'badge-stopped'}`}>{r.status}</span>
                  {r.status_reason && <span className="small muted-text"> {r.status_reason}</span>}
                </td>
                <td className="small">
                  {r.subscription_overdue ? <span className="error">overdue since {r.paid_until}</span>
                    : r.paid_until ? `${r.subscription_plan || 'paid'} to ${r.paid_until}` : '—'}
                </td>
                <td>{r.status === 'pending' ? '—' : r.staff_logins}</td>
                <td className="small">{r.last_sale_at ? fmtWhen(r.last_sale_at) : 'none yet'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
