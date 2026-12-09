// Thin API client. VITE_API_BASE_URL is baked in at build time (Render env var).
const BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '')

export const apiUrl = (path) => (!path ? null : path.startsWith('http') ? path : `${BASE}${path}`)

const ADMIN_KEY = 'wpf_admin_key'
export const getAdminKey = () => sessionStorage.getItem(ADMIN_KEY) || ''
export const setAdminKey = (k) => sessionStorage.setItem(ADMIN_KEY, k)
export const clearAdminKey = () => sessionStorage.removeItem(ADMIN_KEY)

export const getGuestToken = (slug) => sessionStorage.getItem(`wpf_guest_${slug}`) || ''
export const setGuestToken = (slug, t) => sessionStorage.setItem(`wpf_guest_${slug}`, t)

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

async function parseError(res) {
  try {
    const data = await res.json()
    if (typeof data.detail === 'string') return data.detail
    if (Array.isArray(data.detail)) return data.detail.map((d) => d.msg).join(', ')
  } catch {
    /* not json */
  }
  return `Request failed (${res.status})`
}

export async function request(path, { method = 'GET', json, form, admin = false, guestToken, raw = false } = {}) {
  const headers = {}
  if (admin) headers['X-Admin-Key'] = getAdminKey()
  if (guestToken) headers['X-Guest-Token'] = guestToken
  let body
  if (json !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(json)
  } else if (form) {
    body = form
  }
  let res
  try {
    res = await fetch(apiUrl(path), { method, headers, body })
  } catch {
    throw new ApiError('Cannot reach the server. It may be waking up, try again in 30 seconds.', 0)
  }
  if (!res.ok) throw new ApiError(await parseError(res), res.status)
  if (raw) return res
  if (res.status === 204) return null
  return res.json()
}

/** Upload one file with progress (fetch has no upload progress, so XHR). */
export function uploadPhoto(eventId, file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', apiUrl(`/api/admin/events/${eventId}/photos`))
    xhr.setRequestHeader('X-Admin-Key', getAdminKey())
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded, e.total)
    xhr.onload = () => {
      let data = null
      try {
        data = JSON.parse(xhr.responseText)
      } catch {
        /* ignore */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data)
      else reject(new ApiError(data?.detail || `Upload failed (${xhr.status})`, xhr.status))
    }
    xhr.onerror = () => reject(new ApiError('Network error during upload', 0))
    const fd = new FormData()
    fd.append('files', file, file.name)
    xhr.send(fd)
  })
}
