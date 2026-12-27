import { afterEach, describe, expect, it, vi } from 'vitest'

describe('auth silent refresh', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.resetModules()
  })

  it('retries /me once after a successful refresh on 401', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: false,
        status: 401,
        headers: new Headers(),
        text: () => Promise.resolve(JSON.stringify({ detail: 'Not authenticated' })),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: () =>
          Promise.resolve({
            id: '1',
            email: 'a@b.com',
            display_name: 'Ada',
            role: 'user',
          }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: () =>
          Promise.resolve({
            id: '1',
            email: 'a@b.com',
            display_name: 'Ada',
            role: 'user',
          }),
      })
    vi.stubGlobal('fetch', fetchMock)
    const { fetchMeOrNull } = await import('./api')
    await expect(fetchMeOrNull()).resolves.toMatchObject({ display_name: 'Ada' })
    expect(fetchMock.mock.calls.map((c) => String(c[0]).replace(/^https?:\/\/[^/]+/, ''))).toEqual([
      '/api/v1/me',
      '/api/v1/auth/refresh',
      '/api/v1/me',
    ])
  })

  it('treats a failed refresh as logged out', async () => {
    const unauthorized = {
      ok: false,
      status: 401,
      headers: new Headers(),
      text: () => Promise.resolve(JSON.stringify({ detail: 'Not authenticated' })),
    }
    const fetchMock = vi.fn().mockResolvedValue(unauthorized)
    vi.stubGlobal('fetch', fetchMock)
    const { fetchMeOrNull } = await import('./api')
    await expect(fetchMeOrNull()).resolves.toBeNull()
  })
})
