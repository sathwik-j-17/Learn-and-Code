export type FeedSection = 'news' | 'hub'
/** What an item is: drives the type chips and (later) the card's type label. */
export type ItemKind = 'paper' | 'model' | 'repo' | 'news' | 'discussion'
/** The chips above the feed. "all" is the main feed without the noisy Hub items. */
export type TypeFilter = 'all' | 'paper' | 'model' | 'repo' | 'news'
/** "saved" is the reader's own read-later list, not a type. */
export type FeedFilter = TypeFilter | 'saved'
export type SummaryStatus = 'none' | 'ready' | 'failed'

/** A raw feed card: no LLM output, only source text, metadata and a cheap rank score. */
export interface FeedItem {
  id: string
  title: string
  snippet: string
  url: string
  source_name: string
  source_type: string
  section: FeedSection
  kind: ItemKind
  published_at: string | null
  collected_at: string
  metrics: Record<string, number>
  tags: string[]
  extra: Record<string, string>
  rank_score: number
  summary_status: SummaryStatus
  /** Tier 0 of the card, from rules only: one line, read time and up to 3 tags. */
  tldr: string
  read_minutes: number
  card_tags: string[]
  /** Local search only: the query words that matched this post, and where. */
  matched?: string[]
  matched_in?: Array<'title' | 'tags' | 'text'>
  /** Local search: found by keywords, by meaning only, or both. */
  match_via?: '' | 'keyword' | 'meaning' | 'both'
  /** "web" = stored by a web search: findable here, but never part of the home feed. */
  origin?: 'collected' | 'web'
  /** Private to the signed-in reader. */
  bookmarked?: boolean
  feedback?: FeedbackValue
}

/** 1 thumbs up, -1 thumbs down, 0 no vote. */
export type FeedbackValue = 1 | -1 | 0

export interface Feedback {
  item_id: string
  value: 1 | -1
  updated_at: string
}

export interface BookmarkList {
  items: FeedItem[]
  count: number
}

export interface Bookmark {
  id: string
  item_id: string
  created_at: string
  item: FeedItem
}

export interface FeedResponse {
  items: FeedItem[]
  count: number
  section: FeedSection | null
}

/** Plain-language explanation, generated the first time an item is opened and cached. */
export interface Discovery {
  id: string
  raw_item_id: string
  title: string
  summary_30s: string
  problem: string
  how_it_works: string
  why_it_matters: string
  who_should_care: string
  category: string
  deep_dive: string
  uncertainty_notes: string
  relevance_score: number
  source_name: string
  source_type: string
  source_url: string
  source_links: string[]
  model: string
  prompt_version: string
  generated_at: string
  published_at: string | null
  provider: string
  input_tokens: number
  output_tokens: number
  cost_usd: number
  /** summary/v4: summary_30s is the TL;DR; the four prose fields above are empty. */
  kind: ItemKind | ''
  key_points: string[]
  use_it_if: string
  facts: Record<string, string>
  level: 'beginner' | 'intermediate' | 'advanced' | ''
  tags: string[]
}

export interface DeepDiveResponse {
  item_id: string
  cached: boolean
  deep_dive: string
}

export interface ItemDetail {
  item: FeedItem
  summary: Discovery | null
}

export interface SummarizeResponse {
  item_id: string
  cached: boolean
  summary: Discovery
}

export interface AskPaperResponse {
  item: FeedItem
  summary: Discovery
  thread_id: string
  /** True when this request stored a new paper. */
  created: boolean
  cached: boolean
}

export interface PipelineRunResponse {
  ok: boolean
  total_created: number
  sources: Array<{
    source_name: string
    collected: number
    created: number
    duplicates: number
    skipped: number
    failed: number
    duration_ms: number
    errors: string[]
  }>
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
}

export interface ChatSource {
  n: number
  item_id: string
  title: string
  url: string
  source_name: string
}

export interface ChatResponse {
  item_id: string | null
  reply: ChatMessage
  model: string
  context_chunks: number
  /** 0-3 post-specific questions the reader may ask next. */
  follow_ups?: string[]
  /** "in" = answered, "out" = off-topic (redirected), "unsafe" = declined. */
  scope?: 'in' | 'out' | 'unsafe'
  mode?: ChatThreadMode
  /** Library mode: the radar items given to the model, cited in the answer as [n]. */
  sources?: ChatSource[]
  thread_id?: string | null
}

export interface AskConceptResponse {
  concept: string
  definition: string
  sources: ChatSource[]
  related: FeedItem[]
  thread_id: string
  scope: 'in' | 'out' | 'unsafe'
}

export type ChatThreadMode = 'library' | 'post' | 'paper' | 'concept'

export interface ChatThread {
  id: string
  mode: ChatThreadMode
  item_id: string | null
  item_title?: string
  concept?: string
  title: string
  pinned?: boolean
  created_at: string
  updated_at: string
  message_count: number
  last_seq?: number
}

export interface ChatTurn {
  seq: number
  question: string
  answer: string
  sources?: ChatSource[]
  follow_ups?: string[]
  scope?: string
  model?: string
  created_at?: string
}

export interface ChatThreadList {
  threads: ChatThread[]
  next_cursor?: string | null
}

export interface ChatThreadDetail extends ChatThread {
  turns: ChatTurn[]
  has_more?: boolean
  next_before?: number | null
}

export interface ChatTurnView {
  seq?: number
  question: string
  answer?: string
  sources?: ChatSource[]
  followUps?: string[]
  scope?: string
}

/** How the server understood a search: shown above the results. */
export interface SearchInterpretation {
  terms: string[]
  phrases: string[]
  ignored: string[]
  recent: boolean
  popular: boolean
  is_question: boolean
  kinds: string[]
  since_days: number | null
}

export interface SearchResponse {
  interpreted?: SearchInterpretation | null
  query: string
  items: FeedItem[]
  count: number
  mode: 'local' | 'web'
  cached: boolean
  /** status: ok | error | timeout | limit (a free-tier allowance is used up) */
  sources: Array<{ name: string; status: string; found: number; created: number }>
}

/** A metered free-tier web source: "used" of "cap" requests this "period". */
export interface WebQuota {
  name: string
  used: number
  cap: number
  period: 'month' | 'day'
}

export interface RelatedPaper {
  title: string
  url: string
  year: number | null
  citations: number | null
  tldr: string
}

/** status: ok | off (no key on the server) | none (not an arXiv paper) | limit | error */
export interface RelatedPapersResponse {
  status: string
  papers: RelatedPaper[]
}
