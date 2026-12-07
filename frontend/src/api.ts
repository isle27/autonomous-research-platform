export const API = (import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? 'http://localhost:8000' : '/api')).replace(/\/$/, '')
export const DESIGN_PREVIEW = import.meta.env.DEV && import.meta.env.VITE_DESIGN_PREVIEW === '1'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export async function request<T>(path: string, method = 'GET', data?: unknown): Promise<T> {
  if (DESIGN_PREVIEW) {
    const { previewRequest } = await import('./designPreview')
    return previewRequest(path, method, data) as T
  }
  let response: Response
  try {
    response = await fetch(API + path, {
      method, credentials: 'include',
      headers: data === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: data === undefined ? undefined : JSON.stringify(data),
    })
  } catch {
    throw new Error('The research API is unreachable. Check the connection and retry.')
  }
  if (response.status === 204) return undefined as T
  const payload = await response.json().catch(() => undefined)
  if (!response.ok) {
    const detail = payload?.detail
    const message = Array.isArray(detail) ? detail.map(item => item.msg).join(' ') : detail
    throw new ApiError(response.status, message || 'The request could not be completed.')
  }
  if (payload === undefined) throw new Error('The configured research API returned an unexpected response.')
  return payload
}

export async function download(id: string, format: string) {
  if (DESIGN_PREVIEW) throw new Error('Report downloads are available in the configured research workspace.')
  const response = await fetch(API + '/projects/' + id + '/export/' + format, { credentials: 'include' })
  if (!response.ok) throw new Error('The export could not be downloaded.')
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = 'axiom-' + id + '.' + format
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

