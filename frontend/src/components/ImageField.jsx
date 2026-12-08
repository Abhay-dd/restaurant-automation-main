import { useState } from 'react'
import { errorMessage } from '../api/client'
import { menuApi } from '../api/services'

// Dish photo: upload a file (stored by the server) OR paste a web image link. Shows a preview of either.
export default function ImageField({ value, onChange }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [broken, setBroken] = useState(false)

  const upload = async (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    if (file.size > 5 * 1024 * 1024) return setError('Photos can be at most 5 MB')
    setError('')
    setBusy(true)
    try {
      const media = await menuApi.uploadImage(file)
      setBroken(false)
      onChange(media.url)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const isUpload = value?.startsWith('/api/v1/public/media/')
  return (
    <div className="image-field">
      <div className="image-preview">
        {value && !broken ? <img src={value} alt="" onError={() => setBroken(true)} onLoad={() => setBroken(false)} />
          : <span className="muted-text small">{value ? 'cannot load' : 'no photo'}</span>}
      </div>
      <div className="image-inputs">
        <label className="link-btn upload-btn">
          {busy ? 'Uploading…' : 'Upload photo'}
          <input type="file" accept="image/jpeg,image/png,image/webp" onChange={upload} disabled={busy} hidden />
        </label>
        <input aria-label="Image link" type="url" placeholder="…or paste an image link (https://…)" value={isUpload ? '' : value || ''}
          onChange={(e) => { setBroken(false); onChange(e.target.value.trim()) }} />
        {isUpload && <small className="muted-text">Uploaded photo</small>}
        {value && <button type="button" className="link-btn" onClick={() => onChange('')}>Remove photo</button>}
        {broken && value && !isUpload && (
          <small className="error">That link is not an image. In Google Images, open the picture, right-click it and choose “Copy image address”.</small>
        )}
        {error && <small className="error">{error}</small>}
      </div>
    </div>
  )
}
