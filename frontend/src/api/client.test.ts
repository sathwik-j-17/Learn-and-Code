import { afterEach, describe, expect, it, vi } from 'vitest'

async function loadClientAndCallFeed() {
  vi.resetModules()
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    json: () => Promise.resolve({ items: [], count: 0 }),
  })
  vi.stubGlobal('fetch', fetchMock)
  const { fetchFeed } = await import('./client')
  await fetchFeed('all', 5)
  return fetchMock.mock.calls[0][0] as string
}

describe('API base URL', () => {
  afterEach(() => {
    vi.unstubAllEnvs()
    vi.unstubAllGlobals()
  })

  it('uses same-origin relative URLs when VITE_API_URL is unset (Vite proxies /api in dev)', async () => {
    vi.stubEnv('PROD', false)
    vi.stubEnv('VITE_API_URL', undefined as unknown as string)
    expect(await loadClientAndCallFeed()).toBe('/api/v1/feed?limit=5&section=news')
  })

  it('uses same-origin relative URLs in a production build when unset', async () => {
    vi.stubEnv('PROD', true)
    vi.stubEnv('VITE_API_URL', undefined as unknown as string)
    expect(await loadClientAndCallFeed()).toBe('/api/v1/feed?limit=5&section=news')
  })

  it('sends credentials so the session cookie is included', async () => {
    vi.resetModules()
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve({ items: [], count: 0 }),
    })
    vi.stubGlobal('fetch', fetchMock)
    const { fetchFeed } = await import('./client')
    await fetchFeed('all', 5)
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ credentials: 'include' })
  })

  it('honours VITE_API_URL and trims trailing slashes', async () => {
    vi.stubEnv('PROD', true)
    vi.stubEnv('VITE_API_URL', 'https://api.example.com/')
    expect(await loadClientAndCallFeed()).toBe(
      'https://api.example.com/api/v1/feed?limit=5&section=news',
    )
  })
})


describe('feed filters', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('keeps the item id from a failed ask-paper summary', async () => {
    vi.resetModules()
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: { message: 'Summary failed.', item_id: 'i1' } }), {
        status: 502,
      }),
    )
    vi.stubGlobal('fetch', fetchMock)
    const { askPaper } = await import('./client')
    await expect(askPaper('1706.03762')).rejects.toMatchObject({
      status: 502,
      message: 'Summary failed.',
      itemId: 'i1',
    })
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/ask/paper')
  })

  it('lists, saves and removes bookmarks', async () => {
    vi.resetModules()
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: () => Promise.resolve({}) })
    vi.stubGlobal('fetch', fetchMock)
    const { fetchBookmarks, saveBookmark, removeBookmark } = await import('./client')
    await fetchBookmarks()
    await saveBookmark('a')
    await removeBookmark('a')
    const calls = fetchMock.mock.calls.map(([url, init]) => [url, init.method ?? 'GET'])
    expect(calls).toEqual([
      ['/api/v1/me/bookmarks', 'GET'],
      ['/api/v1/me/bookmarks', 'POST'],
      ['/api/v1/me/bookmarks/a', 'DELETE'],
    ])
    expect(fetchMock.mock.calls[1][1].body).toBe(JSON.stringify({ item_id: 'a' }))
  })

  it('sets and clears feedback', async () => {
    vi.resetModules()
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: () => Promise.resolve({}) })
    vi.stubGlobal('fetch', fetchMock)
    const { setFeedback, clearFeedback } = await import('./client')
    await setFeedback('a', -1)
    await clearFeedback('a')
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/me/items/a/feedback')
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: 'PUT', body: '{"value":-1}' })
    expect(fetchMock.mock.calls[1][1]).toMatchObject({ method: 'DELETE' })
  })

  it.each([
    ['all', 'section=news'],
    ['paper', 'kind=paper'],
    ['model', 'kind=model'],
    ['repo', 'kind=repo'],
    ['news', 'kind=news,discussion'],
  ] as const)('asks the feed for the %s chip with %s', async (filter, query) => {
    vi.resetModules()
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: () => Promise.resolve({ items: [] }) })
    vi.stubGlobal('fetch', fetchMock)
    const { fetchFeed } = await import('./client')
    await fetchFeed(filter, 7)
    expect(fetchMock.mock.calls[0][0]).toContain(`/api/v1/feed?limit=7&${query}`)
  })
})

describe('API errors', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('turns FastAPI 422 detail lists into a short message', async () => {
    vi.resetModules()
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 422,
        headers: new Headers(),
        text: () =>
          Promise.resolve(
            JSON.stringify({
              detail: [{ loc: ['body', 'email'], msg: 'String should have at least 3 characters' }],
            }),
          ),
      }),
    )
    const { fetchFeed } = await import('./client')
    await expect(fetchFeed('all', 5)).rejects.toMatchObject({
      status: 422,
      message: 'String should have at least 3 characters',
    })
  })

  it('refreshes once and retries a product 401', async () => {
    vi.resetModules()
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
        json: () => Promise.resolve({ items: [], count: 0, section: 'news' }),
      })
    vi.stubGlobal('fetch', fetchMock)
    const { fetchFeed } = await import('./client')
    await expect(fetchFeed('all', 5)).resolves.toMatchObject({ count: 0 })
    expect(fetchMock.mock.calls.map((call) => String(call[0]))).toEqual([
      '/api/v1/feed?limit=5&section=news',
      '/api/v1/auth/refresh',
      '/api/v1/feed?limit=5&section=news',
    ])
  })

  it('does not refresh auth endpoints on 401', async () => {
    vi.resetModules()
    const fetchMock = vi.fn().mockResolvedValue({
      ok: false,
      status: 401,
      headers: new Headers(),
      text: () => Promise.resolve(JSON.stringify({ detail: 'Invalid email or password' })),
    })
    vi.stubGlobal('fetch', fetchMock)
    const { request } = await import('./client')
    await expect(
      request('/api/v1/auth/login', { method: 'POST', body: '{}' }),
    ).rejects.toMatchObject({ status: 401 })
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('exposes the Retry-After header on a 503', async () => {
    vi.resetModules()
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 503,
        headers: new Headers({ 'Retry-After': '6' }),
        text: () => Promise.resolve(JSON.stringify({ detail: 'busy' })),
      }),
    )
    const { summarizeItem } = await import('./client')
    await expect(summarizeItem('x')).rejects.toMatchObject({
      status: 503,
      retryAfter: 6,
      message: 'busy',
    })
  })
})

describe('deep dive', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('POSTs to the deep-dive endpoint of the item', async () => {
    vi.resetModules()
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve({ item_id: 'a b', cached: false, deep_dive: 'text' }),
    })
    vi.stubGlobal('fetch', fetchMock)
    const { deepDiveItem } = await import('./client')
    await expect(deepDiveItem('a b')).resolves.toMatchObject({ deep_dive: 'text' })
    const [url, init] = fetchMock.mock.calls[0]
    expect(String(url)).toMatch(/\/api\/v1\/items\/a%20b\/deep-dive$/)
    expect(init.method).toBe('POST')
  })
})

describe('searchLocal filters', () => {
  afterEach(() => vi.unstubAllGlobals())

  async function urlFor(options?: Record<string, unknown>) {
    vi.resetModules()
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: () => Promise.resolve({ items: [] }) })
    vi.stubGlobal('fetch', fetchMock)
    const { searchLocal } = await import('./client')
    await searchLocal('how does RAG work?', options)
    return new URL(fetchMock.mock.calls[0][0] as string, 'http://x.test')
  }

  it('sends the query, limit and no filters by default', async () => {
    const url = await urlFor()
    expect(url.searchParams.get('q')).toBe('how does RAG work?')
    expect(url.searchParams.get('limit')).toBe('20')
    expect(url.searchParams.has('kind')).toBe(false)
    expect(url.searchParams.has('since_days')).toBe(false)
  })

  it('maps the type chip and the time window to API filters', async () => {
    const url = await urlFor({ kind: 'news', sinceDays: 7 })
    expect(url.searchParams.get('kind')).toBe('news,discussion')
    expect(url.searchParams.get('since_days')).toBe('7')
  })
})
