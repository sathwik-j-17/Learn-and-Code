import type { ChatThreadMode } from '../types/discovery'

const ID = String.raw`(\d{4}\.\d{4,5})(?:v\d{1,3})?`
const BARE_ID = new RegExp(`^(?:arxiv:\\s*)?${ID}$`, 'i')
const ID_PATH = new RegExp(`^/(?:abs/${ID}|pdf/${ID}(?:\\.pdf)?)/?$`, 'i')
const ARXIV_HOSTS = new Set(['arxiv.org', 'export.arxiv.org'])

/** The base arXiv id in pasted text. Mirrors the server's parse_arxiv_query. */
export function parseArxivQuery(text: string): string | null {
  const value = text.trim()
  if (!value || value.length > 300) return null
  const bare = BARE_ID.exec(value)
  if (bare) return bare[1]
  if (/\s|\\/.test(value)) return null
  const withScheme = value.includes('://') ? value : `https://${value}`
  const match = /^https?:\/\/([^/?#]+)(\/[^?#]*)?/i.exec(withScheme)
  if (!match || !ARXIV_HOSTS.has(match[1].toLowerCase())) return null
  const path = ID_PATH.exec(match[2] ?? '')
  return path ? (path[1] ?? path[2]) : null
}

const QUESTION_START = /^(what|why|how|when|where|who|which|can|could|does|do|is|are|should|explain|compare)\b/i

/** A short topic such as "MCP" or "KV cache": a few words, not a link, id or question. */
export function looksLikeConcept(text: string): boolean {
  const value = text.trim().replace(/\s+/g, ' ')
  if (value.length < 2 || value.length > 80) return false
  if (parseArxivQuery(value) || /^arxiv:/i.test(value)) return false
  if (/:\/\/|^www\.|\.(com|org|net|io|ai|dev)\b/i.test(value)) return false
  if (value.endsWith('?') || !/\p{L}/u.test(value)) return false
  const words = value.split(' ')
  if (words.length > 4) return false
  return !(words.length >= 3 && QUESTION_START.test(value))
}

/** Post and paper threads are both about one item. */
export function isItemThread(mode: ChatThreadMode | undefined): boolean {
  return mode === 'post' || mode === 'paper'
}
