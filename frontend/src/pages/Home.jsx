import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

export default function Home() {
  const [code, setCode] = useState('')
  const nav = useNavigate()
  return (
    <main className="mx-auto flex min-h-screen max-w-xl flex-col items-center justify-center px-6 text-center">
      <p className="text-xs uppercase tracking-[0.3em] text-gold">Wedding Photo Finder</p>
      <h1 className="mt-3 font-serif text-5xl leading-tight text-plum-700">
        Every photo you're in, in one place.
      </h1>
      <p className="mt-4 text-ink/70">
        Scan the QR code at the venue, or type the event code from your invitation.
      </p>
      <form
        className="mt-8 flex w-full gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (code.trim()) nav(`/event/${code.trim().toLowerCase()}`)
        }}
      >
        <input
          className="input"
          placeholder="event code, e.g. priya-arjun-3f9a"
          value={code}
          onChange={(e) => setCode(e.target.value)}
        />
        <button className="btn-primary shrink-0">Open</button>
      </form>
      <div className="mt-16 flex gap-6 text-xs text-ink/40">
        <Link to="/privacy" className="hover:text-plum-600">
          Privacy policy
        </Link>
        <Link to="/admin" className="hover:text-plum-600">
          Photographer login
        </Link>
      </div>
    </main>
  )
}
