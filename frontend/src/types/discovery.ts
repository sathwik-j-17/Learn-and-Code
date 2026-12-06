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
  rank_score: number
  source_name: string
  source_type: string
  source_url: string
  source_links: string[]
  model: string
  prompt_version: string
  generated_at: string
  published_at: string | null
}

export interface FeedResponse {
  items: Discovery[]
  count: number
}

export interface PipelineRunResponse {
  ok: boolean
  total_explained: number
  sources: Array<{
    source_name: string
    collected: number
    created: number
    duplicates: number
    explained: number
    failed: number
    errors: string[]
  }>
}
