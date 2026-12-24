import { describe, expect, it } from 'vitest'
import { safeHref } from './safeUrl'

describe('safeHref', () => {
  it('keeps http(s) URLs and drops other schemes', () => {
    expect(safeHref('https://example.com/a')).toBe('https://example.com/a')
    expect(safeHref('http://example.com/a')).toBe('http://example.com/a')
    expect(safeHref('javascript:alert(1)')).toBeUndefined()
    expect(safeHref('data:text/html,hi')).toBeUndefined()
    expect(safeHref('/relative')).toBeUndefined()
  })
})
