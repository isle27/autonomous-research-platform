import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { SelectField } from './SelectField'
import { Activity, ArrowUpRight, BookOpen, Check, CircleHelp, FileCheck2, FlaskConical, Globe2, Radio, Search, Server, Workflow } from 'lucide-react'
import { DESIGN_PREVIEW, request } from './api'
import { Badge, Empty, ErrorText, Loading, PageHeading, ProjectRow, titleCase } from './ui'
import type { Depth, Health, Model, Preferences, Project } from './types'

const DEPTHS = [
  { name: 'quick', sources: 4, calls: 4, rounds: 1, description: 'A first pass at a focused question.' },
  { name: 'standard', sources: 6, calls: 6, rounds: 2, description: 'A broader scan with room for follow-up.' },
  { name: 'deep', sources: 8, calls: 6, rounds: 2, description: 'More evidence with the same request ceiling.' },
] as const

function useHealth() {
  return useQuery({ queryKey: ['health'], queryFn: () => request<Health>('/health'), staleTime: 30000 })
}

function HealthList() {
  const health = useHealth()
  const entries = [
    [Server, 'Neon PostgreSQL', health.data?.database],
    [Activity, 'Research worker', health.data?.worker],
    [Workflow, 'OpenRouter free inference', health.data?.openrouter],
    [Globe2, 'Keenable discovery', health.data?.search],
  ] as const
  return <><div className="health-list">{entries.map(([Icon, name, online]) => <div key={name}>
    <span><Icon size={16}/>{name}</span><span className={'health ' + (online ? 'online' : '')}><i/>
      {DESIGN_PREVIEW ? 'Preview only' : health.isError ? 'Unknown' : online === undefined ? 'Checking' : online ? 'Connected' : 'Unavailable'}</span>
  </div>)}</div>{health.data?.search_message && <p className="field-note" role="status">{health.data.search_message}</p>}<ErrorText error={health.error}/><button className="text-button" disabled={health.isFetching} onClick={() => void health.refetch()}>Check connections</button></>
}

export function Dashboard({ preferences }: { preferences: Preferences }) {
  const projects = useQuery({ queryKey: ['projects'], queryFn: () => request<Project[]>('/projects'), refetchInterval: 10000 })
  const metrics = useQuery({ queryKey: ['metrics'], queryFn: () => request<{ projects: Record<string, number>; activity: Record<string, number> }>('/metrics'), refetchInterval: 10000 })
  const cache = useQueryClient()
  const navigate = useNavigate()
  const [objective, setObjective] = useState('')
  const [draftDepth, setDraftDepth] = useState<Depth>(preferences.depth)
  const run = useMutation({
    mutationFn: (input: {topic: FormDataEntryValue | null; depth: FormDataEntryValue | null; web_search: boolean}) =>
      request<{id: string}>('/projects', 'POST', input),
    onSuccess: project => {
      void cache.invalidateQueries({ queryKey: ['projects'] })
      navigate('/research/' + project.id)
    },
  })
  const counts = metrics.data?.projects
  const active = counts && (counts.running ?? 0) + (counts.queued ?? 0) + (counts.awaiting_approval ?? 0)
  const recent = projects.data ?? []
  const inFlight = recent.filter(project => ['running', 'queued', 'awaiting_approval', 'paused'].includes(project.status))
  const counters = [
    [Radio, 'Active workflows', active], [FileCheck2, 'Completed reports', counts && (counts.completed ?? 0)],
    [Activity, 'Tool calls', metrics.data && (metrics.data.activity.tool_started ?? 0)],
  ] as const
  return <div className="command-center">
    <PageHeading eyebrow="RESEARCH CONTROL" title="Overview">Start a research run and monitor work in progress.</PageHeading>
    <div className="command-top">
      <section className="command-composer">
        <form onSubmit={event => {
          event.preventDefault()
          if (!preferences.web_search) return
          const form = new FormData(event.currentTarget)
          run.mutate({ topic: form.get('topic'), depth: draftDepth, web_search: true })
        }}>
          <div className="composer-title"><span className="feature-icon"><Workflow size={19}/></span><h2>Start research</h2></div>
          <label htmlFor="command-objective">Research objective</label>
          <textarea id="command-objective" name="topic" rows={3} required maxLength={240} value={objective}
            onChange={event => setObjective(event.target.value)} placeholder="What question should Axiom investigate?"/>
          <div className="composer-actions">
            <SelectField label="Research depth" labelHidden value={draftDepth} onChange={setDraftDepth}
              options={DEPTHS.map(option => ({ value: option.name, label: titleCase(option.name) + ' depth' }))}/>
            {preferences.web_search && <button className="button primary" disabled={run.isPending}><Activity size={16}/>
              {run.isPending ? 'Starting?' : 'Generate plan'}</button>}
            <Link to="/new" state={{ topic: objective, depth: draftDepth }} className="text-button">
              {preferences.web_search ? 'More options' : 'Add sources and configure'} <ArrowUpRight size={14}/></Link>
          </div>
          <ErrorText error={run.error}/>
        </form>
      </section>
      <section className="panel command-health"><div className="section-title"><div><h2>System health</h2><p>Research infrastructure</p></div><Server size={19}/></div><HealthList/></section>
    </div>
    <div className="command-metrics">{counters.map(([Icon, label, value]) => <div key={label}>
      <Icon size={17}/><span>{label}</span><strong>{value?.toLocaleString() ?? '?'}</strong>
    </div>)}</div><ErrorText error={metrics.error}/>
    <div className="command-bottom">
      <section className="panel recent-research"><div className="section-title"><div><h2>Recent research</h2><p>Latest project records</p></div><Link className="text-button" to="/library">View library <ArrowUpRight size={14}/></Link></div>
        <ErrorText error={projects.error}/>
        {projects.isPending ? <Loading/> : recent.length ? recent.slice(0, 5).map(project => <ProjectRow key={project.id} project={project}/>) :
          !projects.isError && <Empty title="Your workspace is ready">New research projects will appear here.</Empty>}
      </section>
      <section className="panel workflow-queue"><div className="section-title"><div><h2>Workflow queue</h2><p>Runs that can still progress</p></div><Radio size={18}/></div>
        {projects.isPending ? <Loading/> : inFlight.length ? inFlight.slice(0, 4).map(project => <ProjectRow key={project.id} project={project}/>) :
          <Empty title="No open workflows">Start research or reopen a session from your library.</Empty>}
      </section>
    </div>
  </div>
}

export function NewResearch({ preferences }: { preferences: Preferences }) {
  const navigate = useNavigate()
  const cache = useQueryClient()
  const draft = useLocation().state as { topic?: string; depth?: Depth } | null
  const [depth, setDepth] = useState<Depth>(draft?.depth ?? preferences.depth)
  const [model, setModel] = useState<Model>(preferences.model)
  const [web, setWeb] = useState(preferences.web_search)
  const create = useMutation({
    mutationFn: (data: unknown) => request<{ id: string }>('/projects', 'POST', data),
    onSuccess: result => { void cache.invalidateQueries({ queryKey: ['projects'] }); navigate('/research/' + result.id) },
  })
  return <>
    <PageHeading eyebrow="RESEARCH DESIGN" title="New research">Set the objective and boundaries for your research team.</PageHeading>
    <div className="form-columns research-layout">
      <form className="panel research-form" onSubmit={event => {
        event.preventDefault()
        const form = new FormData(event.currentTarget)
        create.mutate({ topic: form.get('topic'), scope: form.get('scope'), depth, model, web_search: web,
          urls: String(form.get('urls')).split(/\r?\n/).map(url => url.trim()).filter(Boolean) })
      }}>
        <div className="section-title"><div><h2>Research brief</h2><p>You’ll review the generated plan before discovery begins.</p></div></div>
        <label>Research objective<textarea name="topic" rows={2} required maxLength={240} defaultValue={draft?.topic}
          placeholder="What question would you like to answer?"/></label>
        <label>Scope <small>Optional</small><textarea name="scope" rows={3} maxLength={1200} placeholder="Set a time period, geography, or boundary for the research."/></label>
        <fieldset><legend>Research depth</legend><div className="depth-options">{DEPTHS.map(option =>
          <label className={'depth-option ' + (depth === option.name ? 'selected' : '')} key={option.name}>
            <input type="radio" name="depth" value={option.name} checked={depth === option.name} onChange={() => setDepth(option.name)}/>
            <span><strong>{titleCase(option.name)}</strong><small>{option.sources} sources</small></span>
          </label>)}</div></fieldset>
        <label>Source URLs <small>Optional with web discovery</small><textarea name="urls" rows={3} placeholder="https://example.org/research"/>
          <span className="field-note">Enter one public URL per line.</span></label>
        <details className="advanced"><summary>Advanced settings</summary>
          <SelectField<Model> label="Generation model" value={model} onChange={setModel}
            options={[{ value: 'default', label: 'Default model' }, { value: 'alternative', label: 'Alternative model' }]}/>
          <label className="check"><input type="checkbox" checked={web} onChange={event => setWeb(event.target.checked)}/> Enable Keenable discovery</label>
        </details>
        <ErrorText error={create.error}/>
        <button className="button primary" disabled={create.isPending}><Workflow size={16}/>{create.isPending ? 'Queuing…' : 'Generate plan'}</button>
      </form>
      <aside className="panel form-aside"><div className="section-title"><div><h2>Execution limits</h2><p>{titleCase(depth)} research</p></div><CircleHelp size={18}/></div>
        <p>{DEPTHS.find(option => option.name === depth)?.description}</p>
        <dl>{DEPTHS.filter(option => option.name === depth).map(option => <div key={option.name}>
          <dt>Collected sources</dt><dd>{option.sources}</dd><dt>Model attempts</dt><dd>{option.calls}</dd><dt>Research rounds</dt><dd>{option.rounds}</dd>
        </div>)}</dl><p className="field-note">The worker runs one request at a time using verified free OpenRouter models.</p>
      </aside>
    </div>
  </>
}

export function Library({ mode = 'library' }: { mode?: 'library' | 'observatory' }) {
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const projects = useQuery({ queryKey: ['projects', search, status], queryFn: () =>
    request<Project[]>('/projects?' + new URLSearchParams({ q: search, status })), refetchInterval: 10000 })
  const observe = mode === 'observatory'
  const totals = useQuery({ queryKey: ['metrics'], queryFn: () =>
    request<{ activity: Record<string, number> }>('/metrics'), enabled: observe })
  return <><PageHeading eyebrow={observe ? 'OPERATIONS' : 'RESEARCH COLLECTION'} title={observe ? 'Agent observatory' : 'Research library'}
    >{observe ? 'Inspect agent timings, model requests, tool calls, and workflow transitions for a session.' :
      'Find past research, reopen reports, and resume interrupted sessions.'}</PageHeading>
    {observe && <div className="trace-summary">{[
      ['Model calls', 'model_started'], ['Tool calls', 'tool_started'], ['Agent stages finished', 'agent_completed'], ['Agent failures', 'agent_failed'],
    ].map(([label, key]) => <div key={key}><strong>{totals.data ? (totals.data.activity[key] ?? 0).toLocaleString() : '—'}</strong><span>{label}</span></div>)}</div>}
    {observe && <ErrorText error={totals.error}/>}
    <section className={observe ? 'panel observatory-index' : 'panel library-index'}>
      <div className="filters"><label className="search-field"><Search size={17}/><input aria-label="Search projects" value={search} onChange={event => setSearch(event.target.value)} placeholder="Search research projects"/></label>
        <SelectField label="Filter by status" labelHidden value={status} onChange={setStatus}
          options={[{ value: '', label: 'All statuses' }, ...['queued', 'running', 'awaiting_approval', 'paused', 'completed', 'failed', 'cancelled', 'rejected']
            .map(item => ({ value: item, label: titleCase(item) }))]}/>
      </div>
      {Boolean(projects.data?.length) && <div className="index-head"><span>{observe ? 'Session trace' : 'Research session'}</span><span>Status</span><span>Updated</span></div>}
      <ErrorText error={projects.error}/>
      {projects.isPending ? <Loading/> : projects.data?.length ? projects.data.map(project =>
        <Link key={project.id} className="index-row" to={'/research/' + project.id + (observe ? '?tab=trace' : '')}>
          <span className="index-name"><span className="row-icon">{observe ? <Activity size={17}/> : <BookOpen size={17}/>}</span>
            <span><strong>{project.title}</strong><small>{project.input.fixture ? 'Offline fixture' : titleCase(project.input.depth) + ' research'}</small></span>
          </span><Badge status={project.status}/>
          <time dateTime={project.updated_at}>{new Date(project.updated_at).toLocaleDateString()}</time>
        </Link>) : !projects.isError && <Empty title="No matching research">Try a different search or status.</Empty>}
    </section>
  </>
}

export function Laboratory() {
  const navigate = useNavigate()
  const data = useQuery({ queryKey: ['benchmark'], queryFn: () => request<{name: string; objective: string; scope: string; expected_sources: number; expected_support: string[]}>('/benchmark') })
  const create = useMutation({ mutationFn: () => request<{id: string}>('/projects', 'POST', { topic: data.data?.objective, fixture: true }),
    onSuccess: project => navigate('/research/' + project.id) })
  const completed = useQuery({ queryKey: ['projects', '', 'completed'], queryFn: () => request<Project[]>('/projects?status=completed') })
  return <><PageHeading eyebrow="OPERATIONS" title="Evaluation lab">Measure citation validity, evidence coverage, and workflow execution against stored records.</PageHeading>
    <div className="dashboard-columns lab-layout"><section className="panel lab-panel">
      <div className="section-title"><div><h2>Offline benchmark</h2><p>Controlled evaluation fixture</p></div><FlaskConical size={20}/></div>
      <ErrorText error={data.error}/><ErrorText error={create.error}/>
      {data.isPending && <Loading/>}
      {data.data && <><h3>{data.data.objective}</h3><p>{data.data.scope}</p>
        <p className="field-note">Expected evidence: {data.data.expected_sources} source and measurements of {data.data.expected_support.join(' and ')}.</p>
        <button className="button primary" onClick={() => create.mutate()} disabled={create.isPending}><FlaskConical size={16}/>{create.isPending ? 'Queuing…' : 'Run offline fixture'}</button></>}
    </section><section className="panel lab-panel"><div className="section-title"><div><h2>Evaluation methods</h2><p>How scores are produced</p></div></div>
      <h3>Deterministic checks</h3><p>Compare citation IDs and quotations with collected evidence and count execution outcomes from the trace.</p>
      <h3>Model-based verification</h3><p>The verification agent assesses whether retrieved evidence supports each claim. Its judgments are stored with the evidence and can be reviewed independently.</p>
    </section></div>
    <section className="panel spaced"><div className="section-title"><div><h2>Evaluate a completed report</h2><p>Review and run checks on a stored research session.</p></div></div>
      <ErrorText error={completed.error}/>
      {completed.data?.length ? completed.data.map(project => <Link key={project.id} to={'/research/' + project.id + '?tab=evaluation'} className="project-row">
        <span className="row-icon"><FileCheck2 size={17}/></span><div><strong>{project.title}</strong><small>{project.input.fixture ? 'Offline fixture' : 'Live research'}</small></div><ArrowUpRight size={16}/>
      </Link>) : completed.isPending ? <Loading/> : !completed.isError && <Empty title="No completed reports">Finish a research session to evaluate it.</Empty>}
    </section>
  </>
}

export function SettingsPage({ preferences }: { preferences: Preferences }) {
  const [draft, setDraft] = useState(preferences)
  const { appearance } = preferences
  useEffect(() => setDraft(previous => ({ ...previous, appearance })), [appearance])
  const cache = useQueryClient()
  const health = useHealth()
  const save = useMutation({ mutationFn: () => request('/settings', 'PUT', draft), onSuccess: () => void cache.invalidateQueries({ queryKey: ['me'] }) })
  function change<K extends keyof Preferences>(key: K, value: Preferences[K]) {
    save.reset()
    setDraft(previous => ({ ...previous, [key]: value }))
  }
  return <><PageHeading eyebrow="OPERATIONS" title="Settings">Configure research defaults, model generation, and workspace appearance.</PageHeading>
    <div className="form-columns settings-layout"><form className="panel research-form" onSubmit={event => { event.preventDefault(); save.mutate() }}>
      <div className="section-title"><div><h2>Workspace preferences</h2><p>Generation changes apply to new research sessions.</p></div></div>
      <fieldset className="settings-group"><legend>Workspace</legend><div className="inline-fields">
        <SelectField<Preferences['appearance']> label="Appearance" value={draft.appearance} onChange={value => change('appearance', value)}
          options={[{ value: 'system', label: 'System' }, { value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }]}/>
        <SelectField label="Default depth" value={draft.depth} onChange={value => change('depth', value)}
          options={DEPTHS.map(option => ({ value: option.name, label: titleCase(option.name) }))}/></div>
      <label className="check"><input type="checkbox" checked={draft.reduced_motion} onChange={event => change('reduced_motion', event.target.checked)}/> Reduce workspace animation</label></fieldset>
      <fieldset className="settings-group"><legend>Model generation</legend>
      <SelectField<Model> label="Generation model" value={draft.model} onChange={value => change('model', value)}
        options={[{ value: 'default', label: health.data?.models.default || 'Default model' },
          { value: 'alternative', label: health.data?.models.alternative || 'Alternative model' }]}/>
      <div className="inline-fields">{([
        ['context', 'Input budget setting', 2048, 4096, 256],
        ['output_tokens', 'Maximum output tokens', 350, 1000, 1],
        ['temperature', 'Temperature', 0, .7, .01],
      ] as const).map(([key, label, min, max, step]) => <label key={key}>{label}<input type="number" required min={min} max={max} step={step}
        value={Number.isNaN(draft[key]) ? '' : draft[key]} onChange={event => change(key, event.target.valueAsNumber)}/></label>)}</div>
      <label className="check"><input type="checkbox" checked={draft.web_search} onChange={event => change('web_search', event.target.checked)}/> Enable web discovery by default</label></fieldset>
      <ErrorText error={save.error}/>
      <button className="button primary" disabled={save.isPending}><Check size={16}/>{save.isPending ? 'Saving…' : 'Save preferences'}</button>
      {save.isSuccess && <p className="field-note" role="status">Preferences saved.</p>}
    </form><aside className="panel form-aside"><div className="section-title"><div><h2>Connectivity</h2><p>Configured server providers</p></div></div><HealthList/>
      {health.data?.inference_message && <p className="field-note" role="status">{health.data.inference_message}</p>}
      {health.data && <p className="field-note">Input cap: {Math.min(draft.context * 2, health.data.input_byte_limit).toLocaleString()} bytes. Request timeout: {health.data.timeout_seconds} seconds.</p>}
      {health.data?.quota && <>
        <p className="field-note">Free requests today · You {health.data.quota.user.used}/{health.data.quota.user.limit} · Shared {health.data.quota.global.used}/{health.data.quota.global.limit}</p>
        <p className="field-note">Quota resets {new Date(health.data.quota.reset_at).toLocaleString()} local time.</p>
        {(health.data.quota.user.used >= health.data.quota.user.limit || health.data.quota.global.used >= health.data.quota.global.limit) &&
          <p className="error" role="status">Free inference quota exhausted. Research can resume after the daily reset.</p>}
      </>}
    </aside></div>
  </>
}

