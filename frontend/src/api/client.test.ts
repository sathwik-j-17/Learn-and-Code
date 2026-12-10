import { afterEach, describe, expect, it, vi } from 'vitest'

async function loadClientAndCallFeed() {
  vi.resetModules()
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    json: () => Promise.resolve({ items: [], count: 0 }),
  })
  vi.stubGlobal('fetch', fetchMock)
  const { fetchFeed } = await import('./client')
  await fetchFeed('news', 5)
  return fetchMock.mock.calls[0][0] as string
}

describe('API base URL', () => {
  afterEach(() => {
    vi.unstubAllEnvs()
    vi.unstubAllGlobals()
  })

  it('uses localhost:8000 in dev when VITE_API_URL is unset', async () => {
    vi.stubEnv('PROD', false)
    vi.stubEnv('VITE_API_URL', undefined as unknown as string)
    expect(await loadClientAndCallFeed()).toBe(
      'http://localhost:8000/api/v1/feed?limit=5&section=news',
    )
  })

  it('uses same-origin relative URLs in a production build when unset', async () => {
    vi.stubEnv('PROD', true)
    vi.stubEnv('VITE_API_URL', undefined as unknown as string)
    expect(await loadClientAndCallFeed()).toBe('/api/v1/feed?limit=5&section=news')
  })

  it('honours VITE_API_URL and trims trailing slashes', async () => {
    vi.stubEnv('PROD', true)
    vi.stubEnv('VITE_API_URL', 'https://api.example.com/')
    expect(await loadClientAndCallFeed()).toBe(
      'https://api.example.com/api/v1/feed?limit=5&section=news',
    )
  })
})
