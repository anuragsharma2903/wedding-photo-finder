import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { clearAdminKey, getAdminKey, request, setAdminKey } from '../lib/api.js'

export function AdminShell({ children }) {
  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <header className="mb-8 flex items-center justify-between">
        <Link to="/admin" className="font-serif text-3xl text-plum-700">
          Photographer Studio
        </Link>
        <button
          className="text-sm text-ink/50 hover:text-plum-600"
          onClick={() => {
            clearAdminKey()
            window.location.href = '/admin'
          }}
        >
          Sign out
        </button>
      </header>
      {children}
    </div>
  )
}

export function AdminLogin({ onDone }) {
  const [key, setKey] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <main className="mx-auto flex min-h-screen max-w-sm flex-col justify-center px-6">
      <h1 className="font-serif text-4xl text-plum-700">Photographer login</h1>
      <p className="mt-2 text-sm text-ink/60">
        Enter the <code>ADMIN_SECRET_KEY</code> from your Render environment.
      </p>
      <form
        className="mt-6 space-y-3"
        onSubmit={async (e) => {
          e.preventDefault()
          setBusy(true)
          setErr('')
          setAdminKey(key.trim())
          try {
            await request('/api/admin/login', { method: 'POST', admin: true })
            onDone()
          } catch (ex) {
            clearAdminKey()
            setErr(ex.status === 401 ? 'Wrong key.' : ex.message)
          } finally {
            setBusy(false)
          }
        }}
      >
        <input className="input" type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder="Admin key" autoFocus />
        {err && <p className="text-sm text-red-700">{err}</p>}
        <button className="btn-primary w-full" disabled={busy || !key}>
          {busy ? 'Checking…' : 'Sign in'}
        </button>
      </form>
    </main>
  )
}

export function useAdminGate() {
  const [authed, setAuthed] = useState(Boolean(getAdminKey()))
  return [authed, () => setAuthed(true)]
}

function CreateEvent({ onCreated }) {
  const [form, setForm] = useState({ name: '', event_date: '', access_pin: '', slug: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })
  return (
    <form
      className="card space-y-4"
      onSubmit={async (e) => {
        e.preventDefault()
        setBusy(true)
        setErr('')
        try {
          const body = { name: form.name }
          if (form.event_date) body.event_date = form.event_date
          if (form.access_pin) body.access_pin = form.access_pin
          if (form.slug) body.slug = form.slug
          const ev = await request('/api/admin/events', { method: 'POST', json: body, admin: true })
          setForm({ name: '', event_date: '', access_pin: '', slug: '' })
          onCreated(ev)
        } catch (ex) {
          setErr(ex.message)
        } finally {
          setBusy(false)
        }
      }}
    >
      <h2 className="font-serif text-2xl">New event</h2>
      <div>
        <label className="label">Event name</label>
        <input className="input" required value={form.name} onChange={set('name')} placeholder="Priya & Arjun's Wedding" />
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="label">Date</label>
          <input className="input" type="date" value={form.event_date} onChange={set('event_date')} />
        </div>
        <div>
          <label className="label">Guest PIN (optional)</label>
          <input className="input" value={form.access_pin} onChange={set('access_pin')} placeholder="e.g. 2468" />
        </div>
      </div>
      <div>
        <label className="label">Custom link slug (optional)</label>
        <input className="input" value={form.slug} onChange={set('slug')} placeholder="auto-generated if empty" />
      </div>
      {err && <p className="text-sm text-red-700">{err}</p>}
      <button className="btn-primary" disabled={busy}>
        {busy ? 'Creating…' : 'Create event'}
      </button>
    </form>
  )
}

export default function AdminDashboard() {
  const [authed, markAuthed] = useAdminGate()
  const [events, setEvents] = useState(null)
  const [err, setErr] = useState('')
  const [drive, setDrive] = useState(null)

  const load = () =>
    request('/api/admin/events', { admin: true })
      .then(setEvents)
      .catch((ex) => {
        if (ex.status === 401) {
          clearAdminKey()
          window.location.reload()
        }
        setErr(ex.message)
      })

  useEffect(() => {
    if (authed) load()
  }, [authed])

  if (!authed) return <AdminLogin onDone={markAuthed} />

  return (
    <AdminShell>
      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        <section>
          <h2 className="mb-4 font-serif text-2xl">Your events</h2>
          {err && <p className="text-sm text-red-700">{err}</p>}
          {!events && !err && <p className="text-ink/50">Loading…</p>}
          {events?.length === 0 && <p className="text-ink/50">No events yet. Create one to get started.</p>}
          <div className="space-y-3">
            {events?.map((ev) => (
              <Link key={ev.id} to={`/admin/events/${ev.id}`} className="card flex items-center justify-between hover:border-plum-100">
                <div>
                  <p className="font-serif text-xl text-plum-700">{ev.name}</p>
                  <p className="text-xs text-ink/50">
                    {ev.event_date || 'No date'} · /event/{ev.slug} {ev.has_pin && '· PIN protected'} ·{' '}
                    <span className={ev.search_open ? 'text-green-700' : 'text-red-700'}>
                      search {ev.search_open ? 'on' : 'off'}
                    </span>
                  </p>
                </div>
                <div className="text-right text-sm">
                  <p>{ev.stats.total} photos</p>
                  <p className="text-xs text-ink/50">
                    {ev.stats.faces} faces · {ev.stats.pending + ev.stats.processing} in queue
                  </p>
                </div>
              </Link>
            ))}
          </div>
        </section>
        <aside className="space-y-6">
          <CreateEvent onCreated={load} />
          <div className="card text-sm">
            <h3 className="font-serif text-xl">Google Drive</h3>
            <p className="mt-1 text-ink/60">Check that photo storage is connected before uploading.</p>
            <button
              className="btn-ghost mt-3"
              onClick={async () => {
                setDrive({ loading: true })
                try {
                  setDrive(await request('/api/admin/storage-check', { admin: true }))
                } catch (ex) {
                  setDrive({ error: ex.message })
                }
              }}
            >
              Check storage
            </button>
            {drive?.loading && <p className="mt-2 text-ink/50">Checking…</p>}
            {drive?.error && <p className="mt-2 text-red-700">{drive.error}</p>}
            {drive?.user && (
              <p className="mt-2 text-green-700">
                Connected as {drive.user.emailAddress}
                {drive.storageQuota?.limit &&
                  ` · ${(drive.storageQuota.usage / 1e9).toFixed(1)} of ${(drive.storageQuota.limit / 1e9).toFixed(0)} GB used`}
              </p>
            )}
          </div>
        </aside>
      </div>
    </AdminShell>
  )
}
