/** Allow only absolute http(s) links in the UI. javascript:/data:/relative URLs are dropped. */
export function safeHref(url: string | null | undefined): string | undefined {
  if (!url) return undefined
  try {
    const parsed = new URL(url)
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') return url
  } catch {
    return undefined
  }
  return undefined
}
