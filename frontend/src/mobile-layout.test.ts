import { describe, expect, it } from 'vitest'
import css from './index.css?raw'

// Regression: on phones the opened item used to render below the last card (the layout is
// one column under 900px), so tapping a card looked like nothing happened. jsdom has no
// layout engine, so this guards the stylesheet rule that turns the panel into a sheet.
describe('mobile layout', () => {
  const narrow = css.slice(css.indexOf('@media (max-width: 900px)', css.indexOf('.detail {')))

  it('shows an opened item as a full-screen sheet on narrow screens', () => {
    expect(narrow).toMatch(/\.detail:not\(\.detail--empty\)\s*\{[^}]*position:\s*fixed/)
    expect(narrow).toMatch(/\.detail:not\(\.detail--empty\)\s*\{[^}]*inset:\s*0/)
  })

  it('hides the "open an item" placeholder on narrow screens', () => {
    expect(narrow).toMatch(/\.detail--empty\s*\{[^}]*display:\s*none/)
  })
})
