import { useRef, useState } from 'react'
import { uploadPhoto } from '../lib/api.js'

const ACCEPT = ['image/jpeg', 'image/png', 'image/webp']
const CONCURRENCY = 3

/** Drag-and-drop batch uploader: one file per request, 3 in parallel, with retries. */
export default function UploadDropzone({ eventId, onUploaded }) {
  const input = useRef(null)
  const [drag, setDrag] = useState(false)
  const [state, setState] = useState(null) // {total, done, failed, bytesTotal, bytesDone, errors[]}

  async function start(fileList) {
    const files = [...fileList].filter((f) => ACCEPT.includes(f.type))
    const skipped = fileList.length - files.length
    if (!files.length) {
      setState({ total: 0, done: 0, failed: 0, bytesTotal: 1, bytesDone: 0, errors: ['No JPEG/PNG/WebP files selected'] })
      return
    }
    const progress = new Map()
    const bytesTotal = files.reduce((s, f) => s + f.size, 0)
    const st = { total: files.length, done: 0, failed: 0, bytesTotal, bytesDone: 0, errors: [], running: true }
    if (skipped) st.errors.push(`${skipped} non-image file(s) skipped`)
    setState({ ...st })

    const queue = [...files]
    const refresh = () => {
      st.bytesDone = [...progress.values()].reduce((a, b) => a + b, 0)
      setState({ ...st })
    }

    async function worker() {
      while (queue.length) {
        const file = queue.shift()
        let ok = false
        for (let attempt = 1; attempt <= 3 && !ok; attempt++) {
          try {
            const res = await uploadPhoto(eventId, file, (loaded) => {
              progress.set(file, loaded)
              refresh()
            })
            if (res?.rejected?.length) st.errors.push(`${file.name}: ${res.rejected[0].reason}`)
            ok = true
          } catch (ex) {
            if (ex.status === 401 || attempt === 3) {
              st.errors.push(`${file.name}: ${ex.message}`)
              break
            }
            await new Promise((r) => setTimeout(r, 1500 * attempt))
          }
        }
        progress.set(file, file.size)
        if (ok) st.done++
        else st.failed++
        refresh()
        if (st.done % 10 === 0) onUploaded?.()
      }
    }
    await Promise.all(Array.from({ length: CONCURRENCY }, worker))
    st.running = false
    setState({ ...st })
    onUploaded?.()
  }

  const pct = state ? Math.round((100 * state.bytesDone) / Math.max(1, state.bytesTotal)) : 0

  return (
    <div className="card">
      <div
        className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-12 text-center transition ${
          drag ? 'border-plum-500 bg-plum-50' : 'border-sand hover:border-plum-100'
        }`}
        onClick={() => !state?.running && input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDrag(false)
          if (!state?.running) start(e.dataTransfer.files)
        }}
      >
        <p className="font-serif text-2xl text-plum-700">Drop wedding photos here</p>
        <p className="mt-1 text-sm text-ink/60">or click to choose · JPEG, PNG, WebP · hundreds at once is fine</p>
        <input
          ref={input}
          type="file"
          multiple
          accept={ACCEPT.join(',')}
          className="hidden"
          onChange={(e) => {
            start(e.target.files)
            e.target.value = ''
          }}
        />
      </div>
      {state && state.total > 0 && (
        <div className="mt-4">
          <div className="flex justify-between text-sm">
            <span>
              {state.running ? 'Uploading' : 'Finished'}: {state.done}/{state.total}
              {state.failed > 0 && <span className="text-red-700"> · {state.failed} failed</span>}
            </span>
            <span>{pct}%</span>
          </div>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-sand">
            <div className="h-full bg-plum-600 transition-all" style={{ width: `${pct}%` }} />
          </div>
          {state.running && <p className="mt-2 text-xs text-ink/50">Keep this tab open until the upload finishes.</p>}
        </div>
      )}
      {state?.errors?.length > 0 && (
        <ul className="mt-3 max-h-32 overflow-auto text-xs text-red-700">
          {state.errors.map((e, i) => (
            <li key={i}>{e}</li>
          ))}
        </ul>
      )}
    </div>
  )
}
