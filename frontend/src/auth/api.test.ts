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

  it('rethrows 403 session errors instead of treating them as logged out', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: false,
      status: 403,
      headers: new Headers(),
      text: () => Promise.resolve(JSON.stringify({ detail: 'Origin not allowed' })),
    })
    vi.stubGlobal('fetch', fetchMock)
    const { fetchMeOrNull } = await import('./api')
    await expect(fetchMeOrNull()).rejects.toMatchObject({ status: 403 })
  })

  it('rethrows non-401 session errors instead of treating them as logged out', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      headers: new Headers(),
      text: () => Promise.resolve(JSON.stringify({ detail: 'boom' })),
    })
    vi.stubGlobal('fetch', fetchMock)
    const { fetchMeOrNull } = await import('./api')
    await expect(fetchMeOrNull()).rejects.toMatchObject({ status: 500, message: 'boom' })
  })

  it('coalesces overlapping refresh calls', async () => {
    let resolveRefresh: ((value: unknown) => void) | undefined
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (String(url).includes('/auth/refresh')) {
        return new Promise((resolve) => {
          resolveRefresh = resolve
        })
      }
      return Promise.resolve({
        ok: true,
        json: () =>
          Promise.resolve({
            id: '1',
            email: 'a@b.com',
            display_name: 'Ada',
            role: 'user',
          }),
      })
    })
    vi.stubGlobal('fetch', fetchMock)
    const { refreshSession } = await import('./api')
    const first = refreshSession()
    const second = refreshSession()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    resolveRefresh?.({
      ok: true,
      json: () =>
        Promise.resolve({
          id: '1',
          email: 'a@b.com',
          display_name: 'Ada',
          role: 'user',
        }),
    })
    await expect(Promise.all([first, second])).resolves.toHaveLength(2)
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
