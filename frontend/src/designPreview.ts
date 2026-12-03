import { ApiError } from './api'
import type { Detail, Preferences, Source } from './types'

const preferences: Preferences = {
  appearance: 'light', reduced_motion: false, depth: 'quick', model: 'default',
  temperature: .15, context: 4096, output_tokens: 700, web_search: true,
}

const date = '2026-12-02T12:00:00Z'
const source: Source = {
  id: 'S1', title: 'Archive lighting exercise', url: 'https://example.org/axiom-fixture/archive-lighting',
  excerpt: 'Archive Room A used 12 kWh during the measured week. Archive Room B used 20 kWh during the same week.',
  author: '', published: null, retrieved_at: date, fixture: true,
}
const sample: Detail = {
  id: 'design-sample', title: 'Archive lighting exercise', status: 'completed', created_at: date, updated_at: date,
  directive: null, failures: 0, input: {
    topic: 'Compare lighting energy use in two fictional archive rooms', depth: 'quick', scope: 'Synthetic sample for design review.',
    urls: [], fixture: true, model: 'default',
  },
  events: [], evaluations: [],
  artifacts: {
    plan: { scope: 'Two fictional archive rooms', questions: ['What was the measured weekly usage?'], queries: ['Archive lighting usage'] },
    sources: [source],
    report: {
      title: 'Archive lighting exercise', fixture: true, summary: ['Room A used 12 kWh. Room B used 20 kWh.'],
      conclusions: ['Further measurement would help explain the difference.'],
      limitations: ['Room size and daylight were uncontrolled.'], gaps: [], comparisons: [], retrieval_failures: [],
      references: [source], excluded: [], findings: [{
        claim: 1, statement: 'Room A used 12 kWh during the measured week', source_id: 'S1',
        quote: 'Archive Room A used 12 kWh during the measured week.', reason: 'Controlled sample passage',
        quote_matches: true, result: 'supported',
      }],
    },
  },
}

export function previewRequest(path: string, method: string, data?: unknown): unknown {
  const url = new URL(path, 'http://localhost')
  const route = url.pathname
  if (route === '/me') {
    if (new URLSearchParams(location.search).has('sign-in')) throw new ApiError(401, 'Sign in to continue.')
    const stored = sessionStorage.getItem('axiom-design-preferences')
    return { id: 'design-preview', email: 'preview@example.org', preferences: stored ? JSON.parse(stored) : preferences }
  }
  if (route === '/settings' && method === 'PUT') {
    sessionStorage.setItem('axiom-design-preferences', JSON.stringify(data))
    return data
  }
  if (method !== 'GET') throw new Error('This design preview accepts appearance changes. Research actions require the configured backend.')
  if (route === '/projects') {
    const status = url.searchParams.get('status')
    const q = url.searchParams.get('q')?.toLowerCase()
    return (!status || status === sample.status) && (!q || sample.title.toLowerCase().includes(q)) ? [sample] : []
  }
  if (route === '/projects/design-sample') return sample
  if (route === '/metrics') return { projects: { completed: 1 }, activity: {} }
  if (route === '/health') return { models: { default: 'baidu/ernie-5.5-flash-preview:free', alternative: 'liquid/lfm-3-1.7b:free' },
    timeout_seconds: 90, input_byte_limit: 8192, available_models: [] }
  if (route === '/benchmark') return { name: 'archive-lighting-v1', objective: sample.input.topic,
    scope: 'Controlled synthetic text.', expected_sources: 1, expected_support: ['12 kWh', '20 kWh'] }
  throw new ApiError(404, 'This record is unavailable in the design preview.')
}

