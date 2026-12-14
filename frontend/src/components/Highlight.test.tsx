import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Highlight } from './Highlight'

describe('Highlight', () => {
  it('marks every occurrence, case-insensitive and inside longer names', () => {
    const { container } = render(
      <p>
        <Highlight text="MedGemma and Gemma 2" words={['gemma']} />
      </p>,
    )
    expect(Array.from(container.querySelectorAll('mark')).map((m) => m.textContent)).toEqual([
      'Gemma',
      'Gemma',
    ])
  })

  it('returns the text untouched without words, and escapes regex characters', () => {
    const plain = render(
      <p>
        <Highlight text="no marks (here)" words={[]} />
      </p>,
    )
    expect(plain.container.querySelector('mark')).toBeNull()
    const tricky = render(
      <p>
        <Highlight text="C++ (beta) release" words={['c++', '(beta)']} />
      </p>,
    )
    expect(tricky.container.querySelectorAll('mark')).toHaveLength(2)
  })
})
