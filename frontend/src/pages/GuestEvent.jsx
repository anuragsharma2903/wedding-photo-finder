import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import Gallery from '../components/Gallery.jsx'
import SelfieCamera from '../components/SelfieCamera.jsx'
import { apiUrl, getGuestToken, request, setGuestToken } from '../lib/api.js'

function Frame({ ev, children }) {
  return (
    <main className="mx-auto max-w-5xl px-4 pb-16 pt-10 sm:px-6">
      <header className="mb-8 text-center">
        <p className="text-xs uppercase tracking-[0.3em] text-gold">Find your photos</p>
        <h1 className="mt-2 font-serif text-4xl text-plum-700 sm:text-5xl">{ev?.name || ' '}</h1>
        {ev?.event_date && (
          <p className="mt-1 text-sm text-ink/50">
            {new Date(ev.event_date + 'T00:00:00').toLocaleDateString(undefined, { dateStyle: 'long' })}
          </p>
        )}
      </header>
      {children}
    </main>
  )
}

function PinGate({ slug, onUnlocked }) {
  const [pin, setPin] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <form
      className="card mx-auto max-w-sm text-center"
      onSubmit={async (e) => {
        e.preventDefault()
        setBusy(true)
        setErr('')
        try {
          const { guest_token } = await request(`/api/events/${slug}/unlock`, { method: 'POST', json: { pin } })
          setGuestToken(slug, guest_token)
          onUnlocked(guest_token)
        } catch (ex) {
          setErr(ex.message)
        } finally {
          setBusy(false)
        }
      }}
    >
      <h2 className="font-serif text-2xl">Enter the event PIN</h2>
      <p className="mt-1 text-sm text-ink/60">It's on your invitation or the table card.</p>
      <input
        className="input mt-4 text-center text-2xl tracking-[0.4em]"
        inputMode="numeric"
        autoFocus
        value={pin}
        onChange={(e) => setPin(e.target.value)}
      />
      {err && <p className="mt-2 text-sm text-red-700">{err}</p>}
      <button className="btn-primary mt-4 w-full" disabled={busy || !pin}>
        {busy ? 'Checking…' : 'Continue'}
      </button>
    </form>
  )
}

export default function GuestEvent() {
  const { slug } = useParams()
  const [ev, setEv] = useState(null)
  const [loadErr, setLoadErr] = useState('')
  const [token, setToken] = useState(getGuestToken(slug))
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [result, setResult] = useState(null)

  useEffect(() => {
    request(`/api/events/${slug}`)
      .then(setEv)
      .catch((ex) => setLoadErr(ex.status === 404 ? 'We could not find this event. Check the link.' : ex.message))
  }, [slug])

  async function search(blob) {
    setBusy(true)
    setErr('')
    try {
      const fd = new FormData()
      fd.append('selfie', blob, 'selfie.jpg')
      fd.append('consent', 'true')
      const res = await request(`/api/events/${slug}/search`, { method: 'POST', form: fd, guestToken: token })
      setResult(res)
    } catch (ex) {
      if (ex.status === 403 && /closed/i.test(ex.message)) {
        setEv({ ...ev, search_open: false, closed_message: ex.message })
        return
      }
      if (ex.status === 401) {
        setToken('')
        sessionStorage.removeItem(`wpf_guest_${slug}`)
      }
      setErr(ex.message)
    } finally {
      setBusy(false)
    }
  }

  if (loadErr) return <Frame><p className="text-center text-red-700">{loadErr}</p></Frame>
  if (!ev) return <Frame><p className="text-center text-ink/50">Loading…</p></Frame>
  if (!ev.search_open)
    return (
      <Frame ev={ev}>
        <div className="card mx-auto max-w-md text-center">
          <p className="font-serif text-3xl">Search is closed</p>
          <p className="mt-2 text-sm text-ink/60">{ev.closed_message}</p>
        </div>
      </Frame>
    )
  if (ev.requires_pin && !token) return <Frame ev={ev}><PinGate slug={slug} onUnlocked={setToken} /></Frame>

  if (result) {
    return (
      <Frame ev={ev}>
        <div className="mb-6 flex flex-col items-center gap-3 text-center">
          {result.count > 0 ? (
            <>
              <p className="font-serif text-3xl">
                We found <span className="text-plum-600">{result.count}</span> photo{result.count === 1 ? '' : 's'} of you
              </p>
              <div className="flex flex-wrap justify-center gap-3">
                {result.zip_url && (
                  <a className="btn-primary" href={apiUrl(result.zip_url)}>
                    Download all (.zip)
                  </a>
                )}
                <button className="btn-ghost" onClick={() => setResult(null)}>
                  Search with another photo
                </button>
              </div>
              <p className="text-xs text-ink/50">Tap a photo to view it or download the full-resolution original.</p>
            </>
          ) : (
            <>
              <p className="font-serif text-3xl">No photos found yet</p>
              <p className="max-w-md text-sm text-ink/60">
                The photographer may still be uploading. Try again later, or use a clearer, front-facing photo without
                sunglasses or a hat.
              </p>
              <button className="btn-primary" onClick={() => setResult(null)}>
                Try again
              </button>
            </>
          )}
        </div>
        {result.count > 0 && <Gallery items={result.matches} />}
      </Frame>
    )
  }

  return (
    <Frame ev={ev}>
      <div className="card mx-auto max-w-md">
        <SelfieCamera onCapture={search} disabled={busy || !consent} />
        <label className="mt-6 flex cursor-pointer items-start gap-3 rounded-xl bg-ivory p-4 text-left text-sm">
          <input type="checkbox" className="mt-1 h-4 w-4 accent-plum-600" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          <span className="text-ink/70">
            I agree that my photo is used <b>only</b> to find me in this event's photos. It is processed in memory to
            create a temporary face signature, is <b>never stored</b>, and is discarded as soon as the search finishes.{' '}
            <a href="/privacy" target="_blank" rel="noreferrer" className="text-plum-600 underline">
              Privacy policy
            </a>
          </span>
        </label>
        {!consent && <p className="mt-2 text-center text-xs text-ink/50">Tick the box above to enable the search.</p>}
        {busy && <p className="mt-4 text-center text-sm text-plum-600">Looking through the wedding photos…</p>}
        {err && <p className="mt-4 text-center text-sm text-red-700">{err}</p>}
      </div>
    </Frame>
  )
}
