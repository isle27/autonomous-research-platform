import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, request } from './api'

afterEach(() => vi.unstubAllGlobals())

describe('API transport', () => {
  it('sends credentialed JSON requests', async () => {
    const fetchMock = vi.fn(async () => new Response('{"accepted":true}'))
    vi.stubGlobal('fetch', fetchMock)
    await expect(request('/projects/one/actions', 'POST', { action: 'pause' })).resolves.toEqual({ accepted: true })
    const [, options] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(options.credentials).toBe('include')
    expect(options.body).toBe('{"action":"pause"}')
  })
  it('preserves authentication and validation errors', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{"detail":"Sign in to continue."}', { status: 401 })))
    await expect(request('/me')).rejects.toBeInstanceOf(ApiError)
    await expect(request('/me')).rejects.toMatchObject({ status: 401, message: 'Sign in to continue.' })
  })
  it('handles empty deletes and unreachable hosts', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockRejectedValueOnce(new TypeError('Offline'))
    vi.stubGlobal('fetch', fetchMock)
    await expect(request('/projects/one', 'DELETE')).resolves.toBeUndefined()
    await expect(request('/projects')).rejects.toThrow('research API is unreachable')
  })
})

