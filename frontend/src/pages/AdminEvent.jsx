import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import UploadDropzone from '../components/UploadDropzone.jsx'
import { apiUrl, getAdminKey, request } from '../lib/api.js'
import { AdminLogin, AdminShell, useAdminGate } from './AdminDashboard.jsx'

const STATUS_STYLE = {
  pending: 'bg-amber-100 text-amber-800',
  processing: 'bg-blue-100 text-blue-800',
  done: 'bg-green-100 text-green-800',
  failed: 'bg-red-100 text-red-800',
}

function Stat({ label, value, tone = '' }) {
  return (
    <div className="rounded-xl bg-ivory p-3 text-center">
      <p className={`font-serif text-3xl ${tone}`}>{value}</p>
      <p className="text-xs uppercase tracking-wide text-ink/50">{label}</p>
    </div>
  )
}

function ShareCard({ ev }) {
  const [qr, setQr] = useState(null)
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    let url
    fetch(apiUrl(`/api/admin/events/${ev.id}/qr.png`), { headers: { 'X-Admin-Key': getAdminKey() } })
      .then((r) => r.blob())
      .then((b) => {
        url = URL.createObjectURL(b)
        setQr(url)
      })
      .catch(() => {})
    return () => url && URL.revokeObjectURL(url)
  }, [ev.id, ev.slug])
  return (
    <div className="card">
      <h3 className="font-serif text-xl">Share with guests</h3>
      {qr && <img src={qr} alt="Event QR code" className="mx-auto mt-3 w-48 rounded-lg border border-sand" />}
      <div className="mt-3 flex gap-2">
        <input className="input text-xs" readOnly value={ev.guest_url} onFocus={(e) => e.target.select()} />
        <button
          className="btn-ghost shrink-0"
          onClick={() => {
            navigator.clipboard.writeText(ev.guest_url)
            setCopied(true)
            setTimeout(() => setCopied(false), 1500)
          }}
        >
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      {qr && (
        <a className="btn-primary mt-3 w-full" href={qr} download={`${ev.slug}-qr.png`}>
          Download QR code
        </a>
      )}
      <p className="mt-3 text-xs text-ink/50">Print it on table cards or show it on the screen at the venue.</p>
    </div>
  )
}

function DriveUploadCard({ ev, onSynced }) {
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const [err, setErr] = useState('')
  const sync = async () => {
    setBusy(true)
    setErr('')
    try {
      const r = await request(`/api/admin/events/${ev.id}/sync-drive`, { method: 'POST', admin: true })
      setResult(r)
      onSynced()
    } catch (ex) {
      setErr(ex.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="card space-y-3 text-sm">
      <h3 className="font-serif text-xl">Upload in Google Drive</h3>
      <p className="text-ink/60">
        You can also put photos straight into this event's Drive folder (sub-folders are fine). The app checks the folder
        every 5 minutes, or click <b>Sync now</b>.
      </p>
      {ev.drive_folder_url ? (
        <a className="btn-ghost w-full" href={ev.drive_folder_url} target="_blank" rel="noreferrer">
          Open folder in Google Drive ↗
        </a>
      ) : (
        <p className="text-xs text-amber-700">The Drive folder will be created when you click Sync now.</p>
      )}
      <button className="btn-primary w-full" onClick={sync} disabled={busy}>
        {busy ? 'Checking Drive…' : 'Sync now'}
      </button>
      {result && (
        <div className="rounded-xl bg-ivory p-3 text-xs">
          <p>
            <b>{result.added}</b> new photo(s) found{result.removed > 0 && <>, <b>{result.removed}</b> removed (deleted in Drive)</>}.
          </p>
          {result.skipped_count > 0 && (
            <p className="mt-1 text-amber-700">
              Skipped {result.skipped_count} file(s) that are not JPEG/PNG/WebP (e.g. videos, HEIC): {result.skipped.slice(0, 5).join(', ')}
              {result.skipped_count > 5 && '…'}
            </p>
          )}
          {result.too_big?.length > 0 && <p className="mt-1 text-amber-700">Too large: {result.too_big.slice(0, 5).join(', ')}</p>}
        </div>
      )}
      {err && <p className="text-xs text-red-700">{err}</p>}
      <p className="text-xs text-ink/50">
        Use only the <b>originals</b> folder this button opens. Don't touch the previews/thumbs folders. Deleting a photo in
        Drive removes it from the app at the next sync.
      </p>
    </div>
  )
}

function SearchSwitchCard({ ev, onSaved }) {
  const [closeOn, setCloseOn] = useState(ev.search_closes_on || '')
  const [msg, setMsg] = useState('')
  useEffect(() => setCloseOn(ev.search_closes_on || ''), [ev.search_closes_on])
  const save = async (body) => {
    setMsg('')
    try {
      await request(`/api/admin/events/${ev.id}`, { method: 'PATCH', json: body, admin: true })
      setMsg('Saved')
      onSaved()
    } catch (ex) {
      setMsg(ex.message)
    }
  }
  const on = ev.search_enabled
  const dateClosed = on && !ev.search_open
  return (
    <div className="card space-y-4 text-sm">
      <div className="flex items-center justify-between">
        <h3 className="font-serif text-xl">Guest search</h3>
        <button
          role="switch"
          aria-checked={on}
          onClick={() => save({ search_enabled: !on })}
          className={`relative h-7 w-12 rounded-full transition ${on ? 'bg-green-600' : 'bg-ink/25'}`}
          title={on ? 'Turn guest search OFF' : 'Turn guest search ON'}
        >
          <span className={`absolute top-1 h-5 w-5 rounded-full bg-white shadow transition-all ${on ? 'left-6' : 'left-1'}`} />
        </button>
      </div>
      <p className={ev.search_open ? 'text-green-700' : 'text-red-700'}>
        {ev.search_open
          ? 'ON: guests can search for their photos.'
          : dateClosed
            ? 'CLOSED: the close date has passed. Remove or change the date to reopen.'
            : 'OFF: guests see "Search is closed". Photos and data are kept safe.'}
      </p>
      <div>
        <label className="label">Close search automatically after</label>
        <div className="flex flex-wrap gap-2">
          <input className="input min-w-0 flex-1" type="date" value={closeOn} onChange={(e) => setCloseOn(e.target.value)} />
          <button className="btn-ghost shrink-0" disabled={!closeOn} onClick={() => save({ search_closes_on: closeOn })}>
            Save
          </button>
          {ev.search_closes_on && (
            <button className="btn-ghost shrink-0" onClick={() => save({ search_closes_on: null })}>
              Remove
            </button>
          )}
        </div>
        <p className="mt-1 text-xs text-ink/50">Search stays open for the whole of this day and closes after it ends.</p>
      </div>
      {msg && <p className="text-xs text-plum-600">{msg}</p>}
    </div>
  )
}

function SettingsCard({ ev, onSaved }) {
  const [pin, setPin] = useState('')
  const [threshold, setThreshold] = useState(ev.match_threshold ?? '')
  const [msg, setMsg] = useState('')
  const save = async (body) => {
    setMsg('')
    try {
      await request(`/api/admin/events/${ev.id}`, { method: 'PATCH', json: body, admin: true })
      setMsg('Saved')
      setPin('')
      onSaved()
    } catch (ex) {
      setMsg(ex.message)
    }
  }
  return (
    <div className="card space-y-3 text-sm">
      <h3 className="font-serif text-xl">Settings</h3>
      <div>
        <label className="label">Guest PIN {ev.has_pin ? '(set)' : '(none)'}</label>
        <div className="flex gap-2">
          <input className="input" value={pin} onChange={(e) => setPin(e.target.value)} placeholder="new PIN" />
          <button className="btn-ghost shrink-0" disabled={!pin} onClick={() => save({ access_pin: pin })}>
            Set
          </button>
          {ev.has_pin && (
            <button className="btn-ghost shrink-0" onClick={() => save({ access_pin: '' })}>
              Remove
            </button>
          )}
        </div>
      </div>
      <div>
        <label className="label">Match threshold (default 0.42)</label>
        <div className="flex gap-2">
          <input
            className="input"
            type="number"
            step="0.01"
            min="0.2"
            max="0.9"
            value={threshold}
            onChange={(e) => setThreshold(e.target.value)}
            placeholder="0.42"
          />
          <button className="btn-ghost shrink-0" onClick={() => save({ match_threshold: threshold === '' ? null : Number(threshold) })}>
            Save
          </button>
        </div>
        <p className="mt-1 text-xs text-ink/50">Lower = more photos but more look-alikes. Higher = stricter.</p>
      </div>
      {msg && <p className="text-xs text-plum-600">{msg}</p>}
    </div>
  )
}

export default function AdminEvent() {
  const { id } = useParams()
  const nav = useNavigate()
  const [authed, markAuthed] = useAdminGate()
  const [ev, setEv] = useState(null)
  const [photos, setPhotos] = useState([])
  const [filter, setFilter] = useState('')
  const [err, setErr] = useState('')

  const load = useCallback(async () => {
    try {
      const [e, p] = await Promise.all([
        request(`/api/admin/events/${id}`, { admin: true }),
        request(`/api/admin/events/${id}/photos?limit=60${filter ? `&status=${filter}` : ''}`, { admin: true }),
      ])
      setEv(e)
      setPhotos(p)
      setErr('')
    } catch (ex) {
      setErr(ex.message)
    }
  }, [id, filter])

  useEffect(() => {
    if (!authed) return
    load()
  }, [authed, load])

  // Poll fast while the worker is busy. This also keeps a free Render instance awake.
  const busy = ev && ev.stats.pending + ev.stats.processing > 0
  useEffect(() => {
    if (!authed) return
    const t = setInterval(load, busy ? 4000 : 20000)
    return () => clearInterval(t)
  }, [authed, busy, load])

  if (!authed) return <AdminLogin onDone={markAuthed} />
  if (!ev) return <AdminShell>{err ? <p className="text-red-700">{err}</p> : <p className="text-ink/50">Loading…</p>}</AdminShell>

  const s = ev.stats
  const pct = s.total ? Math.round((100 * (s.done + s.failed)) / s.total) : 0

  return (
    <AdminShell>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-serif text-4xl text-plum-700">{ev.name}</h1>
          <p className="text-sm text-ink/50">
            {ev.event_date || 'No date set'} ·{' '}
            <span className={ev.search_open ? 'text-green-700' : 'text-red-700'}>
              Guest search {ev.search_open ? 'ON' : 'OFF'}
            </span>
          </p>
        </div>
        <button
          className="btn-danger"
          onClick={async () => {
            if (!confirm(`Delete "${ev.name}" and ALL its photos from Google Drive? This cannot be undone.`)) return
            await request(`/api/admin/events/${ev.id}`, { method: 'DELETE', admin: true })
            nav('/admin')
          }}
        >
          Delete event
        </button>
      </div>

      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <div className="space-y-6">
          <UploadDropzone eventId={ev.id} onUploaded={load} />

          <div className="card">
            <div className="flex items-center justify-between">
              <h3 className="font-serif text-xl">Face processing</h3>
              <button
                className="btn-ghost"
                onClick={async () => {
                  const r = await request(`/api/admin/events/${ev.id}/reprocess`, { method: 'POST', admin: true })
                  alert(`${r.requeued} photo(s) re-queued`)
                  load()
                }}
              >
                Retry failed / stuck
              </button>
            </div>
            <div className="mt-4 grid grid-cols-3 gap-3 sm:grid-cols-6">
              <Stat label="Photos" value={s.total} />
              <Stat label="Queued" value={s.pending} tone="text-amber-700" />
              <Stat label="Working" value={s.processing} tone="text-blue-700" />
              <Stat label="Done" value={s.done} tone="text-green-700" />
              <Stat label="Failed" value={s.failed} tone="text-red-700" />
              <Stat label="Faces" value={s.faces} tone="text-plum-600" />
            </div>
            {s.total > 0 && (
              <div className="mt-4 h-2 overflow-hidden rounded-full bg-sand">
                <div className="h-full bg-green-600 transition-all" style={{ width: `${pct}%` }} />
              </div>
            )}
            {busy && (
              <p className="mt-2 text-xs text-ink/50">
                Processing in the background. On the free plan, keep this page open so the server stays awake.
              </p>
            )}
          </div>

          <div className="card">
            <div className="mb-4 flex items-center justify-between">
              <h3 className="font-serif text-xl">Latest photos</h3>
              <select className="input w-auto" value={filter} onChange={(e) => setFilter(e.target.value)}>
                <option value="">All</option>
                <option value="pending">Queued</option>
                <option value="processing">Working</option>
                <option value="done">Done</option>
                <option value="failed">Failed</option>
              </select>
            </div>
            {photos.length === 0 && <p className="text-sm text-ink/50">No photos yet.</p>}
            <div className="grid grid-cols-3 gap-3 sm:grid-cols-4 md:grid-cols-5">
              {photos.map((p) => (
                <div key={p.id} className="group relative overflow-hidden rounded-lg bg-sand">
                  {p.thumb_url ? (
                    <img src={apiUrl(p.thumb_url)} alt={p.filename} loading="lazy" className="aspect-square w-full object-cover" />
                  ) : (
                    <div className="flex aspect-square items-center justify-center p-2 text-center text-[10px] text-ink/50">{p.filename}</div>
                  )}
                  <span className={`absolute left-1 top-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${STATUS_STYLE[p.status]}`}>
                    {p.status === 'done' ? `${p.face_count} faces` : p.status}
                  </span>
                  {p.error && <p className="absolute inset-x-0 bottom-0 bg-red-700/90 p-1 text-[10px] text-white">{p.error.slice(0, 80)}</p>}
                  <button
                    title="Delete photo"
                    className="absolute right-1 top-1 hidden rounded-full bg-white/90 px-2 text-xs text-red-700 group-hover:block"
                    onClick={async () => {
                      if (!confirm('Delete this photo?')) return
                      await request(`/api/admin/photos/${p.id}`, { method: 'DELETE', admin: true })
                      load()
                    }}
                  >
                    ✕
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>

        <aside className="space-y-6">
          <SearchSwitchCard ev={ev} onSaved={load} />
          <DriveUploadCard ev={ev} onSynced={load} />
          <ShareCard ev={ev} />
          <SettingsCard ev={ev} onSaved={load} />
        </aside>
      </div>
    </AdminShell>
  )
}
