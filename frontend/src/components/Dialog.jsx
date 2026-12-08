import { useEffect, useRef, useState } from 'react'

// In-app replacement for window.confirm / window.prompt (same results, but async):
//   if (!(await confirmDialog('Delete this bill?'))) return
//   const reason = await promptDialog('Why cancel this order?')   // null when cancelled
// Native <dialog>.showModal(): focus is trapped, Esc cancels, the page behind is dimmed (figure-ground).
let open = null // set by <DialogHost/>

const DESTRUCTIVE = /^(delete|remove|permanently|deactivate|void|merge|cancel this|make a new qr|stop)/i
const VERB = [
  [/^delete/i, 'Delete'], [/^remove/i, 'Remove'], [/^permanently erase/i, 'Erase'], [/^deactivate/i, 'Deactivate'],
  [/^send/i, 'Send'], [/^make a new qr/i, 'Make new QR'], [/^link/i, 'Link'], [/^merge/i, 'Merge'], [/^cancel this order/i, 'Cancel order'],
]

export function confirmDialog(message, opts = {}) {
  const confirmLabel = opts.confirmLabel || VERB.find(([re]) => re.test(message))?.[1] || 'Confirm'
  const danger = opts.danger ?? DESTRUCTIVE.test(message)
  const cancelLabel = opts.cancelLabel || (/^cancel this order/i.test(message) ? 'Keep order' : 'Go back')
  return open ? open({ kind: 'confirm', message, confirmLabel, cancelLabel, danger }) : Promise.resolve(window.confirm(message))
}

export function promptDialog(message, defaultValue = '', opts = {}) {
  return open
    ? open({ kind: 'prompt', message, defaultValue: defaultValue ?? '', confirmLabel: opts.confirmLabel || 'Save', cancelLabel: 'Cancel', danger: false })
    : Promise.resolve(window.prompt(message, defaultValue))
}

// Several fields in one dialog (instead of a chain of prompts). Resolves to { name: value } or null.
//   const v = await formDialog('Subscription for Cafe X', [{ name: 'plan', label: 'Plan', value: 'basic' }, ...])
// Field: { name, label, value?, type? ('text' | 'date' | 'select'), options?: [[value, label]], placeholder?, hint? }
export function formDialog(title, fields, opts = {}) {
  return open
    ? open({ kind: 'form', message: title, fields, confirmLabel: opts.confirmLabel || 'Save', cancelLabel: 'Cancel', danger: !!opts.danger })
    : Promise.resolve(null)
}

export function DialogHost() {
  const ref = useRef(null)
  const input = useRef(null)
  const [req, setReq] = useState(null)
  const [value, setValue] = useState('')

  useEffect(() => {
    open = (r) => new Promise((resolve) => {
      setValue(r.kind === 'form' ? Object.fromEntries(r.fields.map((f) => [f.name, f.value ?? ''])) : (r.defaultValue ?? ''))
      setReq({ ...r, resolve })
    })
    return () => { open = null }
  }, [])
  useEffect(() => {
    if (!req) return
    const d = ref.current
    if (!d.open) d.showModal()
    if (req.kind !== 'confirm') setTimeout(() => input.current?.select?.() ?? input.current?.focus(), 0)
  }, [req])

  const finish = (result) => {
    ref.current?.close()
    req?.resolve(result)
    setReq(null)
  }
  const ok = () => finish(req.kind === 'confirm' ? true : value)
  const cancel = () => finish(req.kind === 'confirm' ? false : null)

  return (
    <dialog ref={ref} className="app-dialog" onCancel={(e) => { e.preventDefault(); cancel() }}
      onClick={(e) => { if (e.target === ref.current) cancel() }} aria-labelledby="app-dialog-msg">
      {req && (
        <form method="dialog" onSubmit={(e) => { e.preventDefault(); ok() }}>
          {req.kind === 'form'
            ? <h3 id="app-dialog-msg" className="app-dialog-title">{req.message}</h3>
            : <p id="app-dialog-msg" className="app-dialog-msg">{req.message}</p>}
          {req.kind === 'form' && (
            <div className="app-dialog-fields">
              {req.fields.map((f, i) => (
                <label key={f.name} className="field-inline">
                  <span className="field-label">{f.label}</span>
                  {f.type === 'select' ? (
                    <select ref={i === 0 ? input : undefined} value={value[f.name]} onChange={(e) => setValue((v) => ({ ...v, [f.name]: e.target.value }))}>
                      {f.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </select>
                  ) : (
                    <input ref={i === 0 ? input : undefined} type={f.type || 'text'} placeholder={f.placeholder} value={value[f.name]}
                      onChange={(e) => setValue((v) => ({ ...v, [f.name]: e.target.value }))} />
                  )}
                  {f.hint && <span className="small muted-text">{f.hint}</span>}
                </label>
              ))}
            </div>
          )}
          {req.kind === 'prompt' && (
            <input ref={input} value={value} onChange={(e) => setValue(e.target.value)} aria-labelledby="app-dialog-msg" />
          )}
          <div className="app-dialog-actions">
            <button type="button" className="secondary" onClick={cancel}>{req.cancelLabel}</button>
            <button type="submit" className={req.danger ? 'danger' : ''} autoFocus={req.kind === 'confirm' && !req.danger}>{req.confirmLabel}</button>
          </div>
        </form>
      )}
    </dialog>
  )
}
