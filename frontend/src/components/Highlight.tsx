import type { ReactNode } from 'react'

function escape(word: string): string {
  return word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/** Wraps every occurrence of the given words in <mark> (case-insensitive, part-of-word too). */
export function Highlight({ text, words }: { text: string; words?: string[] }): ReactNode {
  const usable = (words ?? []).map((w) => w.trim()).filter((w) => w.length >= 2)
  if (usable.length === 0 || !text) return text
  const pattern = new RegExp(`(${usable.map(escape).join('|')})`, 'gi')
  const parts = text.split(pattern)
  return parts.map((part, index) =>
    index % 2 === 1 ? <mark key={index}>{part}</mark> : <span key={index}>{part}</span>,
  )
}
