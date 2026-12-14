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

  // Root cause of the clipped summary on phones: a grid whose single column is "auto" grows to
  // the widest unbreakable word in a card, the page became wider than the screen, the browser
  // widened the layout viewport, and the fixed full-screen sheet no longer lined up with it.
  it('lets the feed column shrink below its widest word', () => {
    expect(css).toMatch(/\.feed\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/)
    expect(css).toMatch(/\.card__title,\s*\.card__summary\s*\{[^}]*overflow-wrap:\s*anywhere/)
  })

  it('keeps the chat box usable on phones (16px input, sticky, big tap targets)', () => {
    const chat = css.slice(css.lastIndexOf('@media (max-width: 900px)'))
    expect(chat).toMatch(/\.chat__form input\s*\{[^}]*font-size:\s*16px/)
    expect(chat).toMatch(/\.chat__form\s*\{[^}]*position:\s*sticky/)
    expect(chat).toMatch(/\.chat__chip\s*\{[^}]*min-height:\s*44px/)
  })
})
