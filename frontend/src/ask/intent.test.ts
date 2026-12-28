import { describe, expect, it } from 'vitest'
import { looksLikeConcept, parseArxivQuery } from './intent'

describe('looksLikeConcept', () => {
  it.each(['MCP', 'LoRA', 'KV cache', 'retrieval augmented generation'])('accepts %s', (text) => {
    expect(looksLikeConcept(text)).toBe(true)
  })
  it.each([
    'a',
    '1706.03762',
    'https://example.com',
    'how does RAG work',
    'RAG?',
    'one two three four five',
    '12345',
    'x'.repeat(81),
  ])('rejects %s', (text) => {
    expect(looksLikeConcept(text)).toBe(false)
  })
})

describe('parseArxivQuery', () => {
  it.each([
    ['1706.03762', '1706.03762'],
    ['1706.03762v2', '1706.03762'],
    ['arXiv:1706.03762', '1706.03762'],
    ['https://arxiv.org/abs/1706.03762', '1706.03762'],
    ['https://arxiv.org/pdf/1706.03762.pdf', '1706.03762'],
    ['https://export.arxiv.org/abs/1706.03762?x=1', '1706.03762'],
    ['arxiv.org/abs/1706.03762', '1706.03762'],
    ['https://example.com/abs/1706.03762', null],
    ['https://arxiv.org.evil.com/abs/1706.03762', null],
    ['attention', null],
  ])('%s -> %s', (text, expected) => {
    expect(parseArxivQuery(text)).toBe(expected)
  })
})
