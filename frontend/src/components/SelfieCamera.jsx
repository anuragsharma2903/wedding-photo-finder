import { useEffect, useRef, useState } from 'react'

/**
 * Live front-camera capture with an upload fallback.
 * Calls onCapture(Blob). The image never leaves memory except for the search request.
 */
export default function SelfieCamera({ onCapture, disabled }) {
  const video = useRef(null)
  const streamRef = useRef(null)
  const fileInput = useRef(null)
  const [mode, setMode] = useState('idle') // idle | live | preview
  const [preview, setPreview] = useState(null)
  const [blob, setBlob] = useState(null)
  const [err, setErr] = useState('')

  const stop = () => {
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
  }
  useEffect(() => () => {
    stop()
  }, [])
  useEffect(() => () => preview && URL.revokeObjectURL(preview), [preview])

  async function openCamera() {
    setErr('')
    if (!navigator.mediaDevices?.getUserMedia) {
      fileInput.current?.click()
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 1280 } },
        audio: false,
      })
      streamRef.current = stream
      setMode('live')
      requestAnimationFrame(() => {
        if (video.current) {
          video.current.srcObject = stream
          video.current.play().catch(() => {})
        }
      })
    } catch {
      setErr('Camera not available. You can upload a photo instead.')
    }
  }

  function snap() {
    const v = video.current
    if (!v?.videoWidth) return
    const c = document.createElement('canvas')
    c.width = v.videoWidth
    c.height = v.videoHeight
    const ctx = c.getContext('2d')
    ctx.translate(c.width, 0) // un-mirror so the saved image matches reality
    ctx.scale(-1, 1)
    ctx.drawImage(v, 0, 0)
    c.toBlob(
      (b) => {
        stop()
        accept(b)
      },
      'image/jpeg',
      0.92,
    )
  }

  function accept(b) {
    setBlob(b)
    setPreview(URL.createObjectURL(b))
    setMode('preview')
  }

  return (
    <div className="flex flex-col items-center">
      <div className="relative aspect-[3/4] w-full max-w-xs overflow-hidden rounded-3xl bg-sand shadow-inner">
        {mode === 'live' && (
          <>
            <video ref={video} playsInline muted className="h-full w-full -scale-x-100 object-cover" />
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
              <div className="h-3/5 w-3/5 rounded-[50%] border-2 border-white/80 shadow-[0_0_0_9999px_rgba(0,0,0,0.25)]" />
            </div>
          </>
        )}
        {mode === 'preview' && preview && <img src={preview} alt="Your selfie" className="h-full w-full object-cover" />}
        {mode === 'idle' && (
          <div className="flex h-full flex-col items-center justify-center p-6 text-center text-ink/50">
            <svg viewBox="0 0 24 24" className="h-14 w-14" fill="none" stroke="currentColor" strokeWidth="1.2">
              <circle cx="12" cy="9" r="4" />
              <path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6" />
            </svg>
            <p className="mt-3 text-sm">Face the camera in good light, no sunglasses</p>
          </div>
        )}
      </div>

      {err && <p className="mt-3 text-sm text-red-700">{err}</p>}

      <div className="mt-5 flex flex-wrap justify-center gap-3">
        {mode === 'idle' && (
          <>
            <button className="btn-primary" onClick={openCamera} disabled={disabled}>
              Take a selfie
            </button>
            <button className="btn-ghost" onClick={() => fileInput.current?.click()} disabled={disabled}>
              Upload a photo
            </button>
          </>
        )}
        {mode === 'live' && (
          <>
            <button className="btn-primary" onClick={snap}>
              Capture
            </button>
            <button
              className="btn-ghost"
              onClick={() => {
                stop()
                setMode('idle')
              }}
            >
              Cancel
            </button>
          </>
        )}
        {mode === 'preview' && (
          <>
            <button className="btn-primary" onClick={() => onCapture(blob)} disabled={disabled}>
              {disabled ? 'Searching…' : 'Find my photos'}
            </button>
            <button
              className="btn-ghost"
              disabled={disabled}
              onClick={() => {
                setBlob(null)
                setMode('idle')
              }}
            >
              Retake
            </button>
          </>
        )}
      </div>
      <input
        ref={fileInput}
        type="file"
        accept="image/*"
        capture="user"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0]
          if (f) accept(f)
          e.target.value = ''
        }}
      />
    </div>
  )
}
