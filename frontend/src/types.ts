export type Depth = 'quick' | 'standard' | 'deep'
export type Model = 'default' | 'alternative'
export type Preferences = {
  appearance: 'system' | 'light' | 'dark'
  reduced_motion: boolean
  depth: Depth
  model: Model
  temperature: number
  context: number
  output_tokens: number
  web_search: boolean
}
export type Account = { id: string; email: string; preferences: Preferences }
export type Trace = {
  id: number; kind: string; created_at: string
  data: { agent?: string; status?: string; name?: string; action?: string; duration?: number;
    error?: string; reason?: string; model?: string; provider?: string; input_tokens?: number; output_tokens?: number;
    query?: string; url?: string }
}
export type Plan = { scope: string; questions: string[]; queries: string[] }
export type Source = {
  id: string; title: string; url: string; excerpt: string; author: string
  published: string | null; retrieved_at: string; fixture: boolean
}
export type Claim = {
  statement: string; quote: string; source_id: string; claim: number; reason: string
  result: 'supported' | 'unsupported' | 'contradicted'; quote_matches: boolean
}
export type Failure = { target: string; reason: string }
export type Report = {
  title: string; fixture: boolean; summary: string[]; conclusions: string[]; limitations: string[]
  findings: Claim[]; excluded: Claim[]; references: Source[]; gaps: string[]
  comparisons: string[]; retrieval_failures: Failure[]
  calculations?: { description: string; source_ids: string[]; claims: number[] }[]
}
export type Project = {
  id: string; title: string; status: string; created_at: string; updated_at: string
  directive: string | null; failures: number
  input: { topic: string; depth: Depth; scope: string; urls: string[]; fixture: boolean; model: Model }
}
export type Detail = Project & {
  artifacts: { plan?: Plan; sources?: Source[]; verification?: { results: Claim[] };
    analysis?: { claims: Pick<Claim, 'statement' | 'quote' | 'source_id'>[] }; report?: Report; failures?: Failure[] }
  events: Trace[]
  evaluations: { id: number; created_at: string; data: Record<string, unknown> }[]
}
export type Health = { database: boolean; worker: boolean; openrouter: boolean; search: boolean; models: Record<Model, string>;
  available_models: string[]; inference_message?: string; search_message?: string | null; input_byte_limit: number; timeout_seconds: number;
  quota?: { user: { used: number; limit: number }; global: { used: number; limit: number }; reset_at: string } }

