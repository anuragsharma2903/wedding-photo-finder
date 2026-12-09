import { useCallback, useEffect, useState } from 'react'
import { apiUrl } from '../lib/api.js'

/** Responsive grid + keyboard/swipe-friendly lightbox. */
export default function Gallery({ items }) {
  const [open, setOpen] = useState(-1)
  const close = () => setOpen(-1)
  const step = useCallback((d) => setOpen((i) => (i + d + items.length) % items.length), [items.length])

  useEffect(() => {
    if (open < 0) return
    const onKey = (e) => {
      if (e.key === 'Escape') close()
      if (e.key === 'ArrowRight') step(1)
      if (e.key === 'ArrowLeft') step(-1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, step])

  const cur = items[open]
  let touchX = null

  return (
    <>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-4">
        {items.map((m, i) => (
          <button key={m.photo_id} className="overflow-hidden rounded-xl bg-sand" onClick={() => setOpen(i)}>
            <img
              src={apiUrl(m.thumb_url || m.preview_url)}
              alt=""
              loading="lazy"
              className="aspect-square w-full object-cover transition duration-300 hover:scale-105"
            />
          </button>
        ))}
      </div>

      {cur && (
        <div
          className="fixed inset-0 z-50 flex flex-col bg-black/95"
          onTouchStart={(e) => (touchX = e.touches[0].clientX)}
          onTouchEnd={(e) => {
            if (touchX === null) return
            const dx = e.changedTouches[0].clientX - touchX
            if (Math.abs(dx) > 50) step(dx < 0 ? 1 : -1)
            touchX = null
          }}
        >
          <div className="flex items-center justify-between p-3 text-sm text-white/80">
            <span>
              {open + 1} / {items.length}
            </span>
            <div className="flex gap-2">
              <a className="btn bg-white text-ink" href={apiUrl(cur.download_url)}>
                Download original
              </a>
              <button className="btn text-white" onClick={close} aria-label="Close">
                ✕
              </button>
            </div>
          </div>
          <div className="relative flex flex-1 items-center justify-center overflow-hidden px-2 pb-4">
            <img src={apiUrl(cur.preview_url || cur.thumb_url)} alt="" className="max-h-full max-w-full object-contain" />
            {items.length > 1 && (
              <>
                <button className="absolute left-2 rounded-full bg-white/10 px-3 py-2 text-2xl text-white hover:bg-white/20" onClick={() => step(-1)}>
                  ‹
                </button>
                <button className="absolute right-2 rounded-full bg-white/10 px-3 py-2 text-2xl text-white hover:bg-white/20" onClick={() => step(1)}>
                  ›
                </button>
              </>
            )}
          </div>
        </div>
      )}
    </>
  )
}
