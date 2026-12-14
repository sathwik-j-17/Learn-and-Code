import { describe, expect, it } from 'vitest'
import css from './index.css?raw'

// jsdom has no layout engine, so these guard the stylesheet rules that make the page work on
// phones. The first one is a regression: the opened item used to render below the last card.
describe('mobile layout', () => {
  const narrow = css.slice(css.indexOf('@media (max-width: 900px)'))

  it('shows an opened item as a full-screen sheet on narrow screens', () => {
    expect(narrow).toMatch(/\.inspector--item\s*\{[^}]*inset:\s*0/)
    expect(narrow).toMatch(/\.inspector\s*\{[^}]*position:\s*fixed/)
  })

  it('shows the Ask AI panel as a bottom sheet with a dimmed backdrop', () => {
    expect(narrow).toMatch(/\.inspector--ask\s*\{[^}]*bottom:\s*0/)
    expect(narrow).toMatch(/\.inspector--ask\s*\{[^}]*border-radius:\s*18px 18px 0 0/)
    expect(narrow).toMatch(/\.sheet-backdrop\s*\{[^}]*display:\s*block/)
  })

  it('hides the sheet backdrop on desktop', () => {
    expect(css).toMatch(/\.sheet-backdrop\s*\{\s*display:\s*none/)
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

  it('keeps the search box at 16px so iOS does not zoom the page', () => {
    expect(css).toMatch(/\.omnibox input\s*\{[^}]*font-size:\s*16px/)
  })
})
