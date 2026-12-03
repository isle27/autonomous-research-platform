import { lazy, Suspense, useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, ArrowUpRight, BookOpen, Check, ChevronRight, ClipboardList, Download, FileText, FlaskConical, Globe2, Pause, PenLine, Play, ScanSearch, ShieldCheck, Square, Trash2 } from 'lucide-react'
import { API, download, request } from './api'
import { Badge, Empty, ErrorText, Loading, PageHeading, titleCase, useVisible } from './ui'
import type { Claim, Detail, Plan, Report, Source, Trace } from './types'

const stages = [
  ['planning', 'Planning', ClipboardList], ['approval', 'Approval', ShieldCheck],
  ['research', 'Discovery', Globe2], ['analysis', 'Analysis', ScanSearch],
  ['verification', 'Verification', ShieldCheck], ['report', 'Writing', PenLine],
] as const
const tabs = [['workflow', 'Workflow', Activity], ['evidence', 'Evidence', BookOpen],
  ['report', 'Report', FileText], ['trace', 'Observatory', ScanSearch], ['evaluation', 'Evaluation', FlaskConical]] as const
const terminal = ['completed', 'failed', 'cancelled', 'rejected']
const TimingChart = lazy(() => import('./TimingChart'))

function useDetail(id: string) {
  const client = useQueryClient()
  const detail = useQuery({ queryKey: ['research', id], queryFn: () => request<Detail>('/projects/' + id),
    refetchInterval: query => terminal.includes(query.state.data?.status ?? '') ? false : 8000 })
  const streaming = detail.isSuccess && !terminal.includes(detail.data.status)
  const [hasStream, setHasStream] = useState(false)
  useEffect(() => {
    if (!streaming) return
    const after = client.getQueryData<Detail>(['research', id])?.events.at(-1)?.id ?? 0
    const stream = new EventSource(API + '/projects/' + id + '/events?after=' + after, { withCredentials: true })
    let timer: number | undefined
    function invalidate() {
      if (timer === undefined) timer = window.setTimeout(() => {
        timer = undefined
        void client.invalidateQueries({ queryKey: ['research', id] })
        void client.invalidateQueries({ queryKey: ['metrics'] })
      }, 250)
    }
    stream.onopen = () => setHasStream(true)
    stream.onmessage = invalidate
    stream.onerror = () => setHasStream(false)
    stream.addEventListener('end', () => { stream.close(); setHasStream(false); invalidate() })
    return () => { stream.close(); clearTimeout(timer); setHasStream(false) }
  }, [id, client, streaming])
  return { detail, hasStream: streaming && hasStream }
}

function PlanEditor({ plan, submit, pending }: { plan: Plan; submit: (action: string, plan?: Plan) => void; pending: boolean }) {
  return <form className="panel research-form" onSubmit={event => {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const lines = (key: string) => String(data.get(key)).split(/\r?\n/).map(line => line.trim()).filter(Boolean)
    submit('approve', { scope: String(data.get('scope')), questions: lines('questions'), queries: lines('queries') })
  }}><div className="section-title"><div><h2>Review the research plan</h2><p>Approve the plan to start evidence collection.</p></div><ShieldCheck size={20}/></div>
    <div className="field"><label htmlFor="plan-scope">Scope</label><textarea id="plan-scope" name="scope" rows={2} defaultValue={plan.scope} required maxLength={1200}/></div>
    <div className="planning-grid">
      <div className="field"><label htmlFor="plan-questions">Research questions <small>One per line</small></label><textarea id="plan-questions" name="questions" rows={3} defaultValue={plan.questions.join('\n')} required maxLength={1204}/></div>
      <div className="field"><label htmlFor="plan-queries">Search queries <small>One per line</small></label><textarea id="plan-queries" name="queries" rows={3} defaultValue={plan.queries.join('\n')} required maxLength={1204}/></div>
    </div>
    <div className="actions"><button className="button primary" disabled={pending}><Check size={16}/> Approve plan</button>
      <button className="button" type="button" disabled={pending} onClick={() => submit('reject')}>Reject plan</button></div>
  </form>
}

function StageMap({ project }: { project: Detail }) {
  const [selection, setSelection] = useState<string>()
  const ref = useVisible<HTMLElement>()
  const last = project.events.findLast(event => event.kind.startsWith('agent_'))
  const active = project.status === 'awaiting_approval' ? 'approval' :
    project.status === 'running' && last?.kind === 'agent_started' ? last.data.agent : undefined
  const selected = selection ?? active ?? last?.data.agent ?? 'planning'
  const history = project.events.filter(event => event.data.agent === selected ||
    (selected === 'approval' && ['awaiting_approval', 'rejected'].includes(event.data.status ?? '')))
  return <section ref={ref} className="panel">
    <div className="section-title"><div><h2>Agent workflow</h2><p>{active ? titleCase(active) + ' is the current stage.' : 'Select a stage to inspect its execution.'}</p></div><Activity size={19}/></div>
    <div className="stage-map">{stages.map(([id, label, Icon]) => {
      const done = id === 'approval' ? project.events.some(event => event.data.agent === 'research') :
        project.events.some(event => event.kind === 'agent_completed' && event.data.agent === id)
      return <button key={id} aria-pressed={selected === id} className={'stage ' + (active === id ? 'active ' : '') + (done ? 'done' : '')} onClick={() => setSelection(id)}>
        <span className="stage-node"><Icon size={19}/></span><strong>{label}</strong><small>{active === id ? id === 'approval' ? 'Review required' : 'In progress' : done ? 'Complete' : 'Pending'}</small>
      </button>
    })}</div>
    <div className="stage-detail"><strong>{stages.find(item => item[0] === selected)?.[1]}</strong>
      <span>{history.length ? describe(history.at(-1)!) : 'No execution events for this stage yet.'}</span></div>
  </section>
}

function describe(event: Trace) {
  return [event.data.agent || event.data.name || event.data.action || event.data.status || titleCase(event.kind),
    event.data.name || event.data.agent ? titleCase(event.kind.replace(/^(agent|tool|model|fixture)_/, '')) : '',
    event.data.duration === undefined ? '' : event.data.duration.toFixed(2) + ' s',
    event.data.error || event.data.reason || ''].filter(Boolean).join(' · ')
}

function Timeline({ events, expanded = false }: { events: Trace[]; expanded?: boolean }) {
  const visible = expanded ? events : events.slice(-8)
  return <>{!visible.length ? <Empty title="Waiting for activity">Execution events appear here as the worker runs.</Empty> :
    <ol className="timeline">{visible.slice().reverse().map(event => <li key={event.id}>
      <div className={'timeline-mark ' + (event.kind.endsWith('failed') ? 'failed' : '')}/><div>
        <strong>{describe(event)}</strong>
        {expanded && (event.data.provider || event.data.model || event.data.query || event.data.url) &&
          <small>{[event.data.provider, event.data.model || event.data.query || event.data.url].filter(Boolean).join(' · ')}</small>}
        {expanded && event.data.input_tokens !== undefined && <small>{event.data.input_tokens ?? '—'} input / {event.data.output_tokens ?? '—'} output tokens</small>}
      </div><time dateTime={event.created_at}>{new Date(event.created_at).toLocaleTimeString()}</time></li>)}</ol>}</>
}

function Observatory({ project }: { project: Detail }) {
  const events = project.events.filter(event => event.kind === 'agent_completed' || event.kind === 'agent_failed')
  const chart = stages.filter(([id]) => events.some(event => event.data.agent === id)).map(([id, name]) => ({
    name, seconds: Number(events.filter(event => event.data.agent === id).reduce((sum, event) => sum + (event.data.duration ?? 0), 0).toFixed(2)),
  }))
  const first = project.events[0]?.created_at
  const finish = project.events.filter(event => event.kind === 'workflow' && event.data.status === project.status).at(-1)?.created_at
  const duration = first && terminal.includes(project.status) && finish ? (Date.parse(finish) - Date.parse(first)) / 1000 : null
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.dataset.reduce === 'true'
  return <div className="stack"><section className="panel"><div className="section-title"><div><h2>Execution performance</h2>
    <p>{duration === null ? 'Elapsed work by agent stage' : 'Total session duration · ' + duration.toFixed(1) + ' s including pauses'}</p></div><Activity size={18}/></div>
    {chart.length ? <><div className="chart" aria-hidden="true"><Suspense fallback={null}><TimingChart data={chart} reduce={reduce}/></Suspense></div>
      <p className="field-note">{chart.map(item => item.name + ' ' + item.seconds + ' s').join(' · ')}</p></> :
      <Empty title="No agent timings yet">The chart uses durations recorded by the worker.</Empty>}
  </section><section className="panel"><div className="section-title"><div><h2>Execution trace</h2><p>Model, tool, agent, and workflow events</p></div></div>
    <Timeline events={project.events} expanded/></section></div>
}

function SourceCard({ source, claims }: { source: Source; claims: Claim[] }) {
  return <details className="source-card" id={'source-' + source.id}><summary><span className="source-id">{source.id}</span>
    <span><strong>{source.title}</strong><small>{new URL(source.url).hostname} · {source.fixture ? 'Synthetic fixture' : 'Web source'}</small></span>
    <ChevronRight size={17}/></summary><div className="source-body">
    {!source.fixture && <a className="text-button" href={source.url} target="_blank" rel="noreferrer">Open original source <ArrowUpRight size={14}/></a>}
    <p className="field-note">{source.url}</p><p className="field-note">Retrieved {new Date(source.retrieved_at).toLocaleString()}
      {source.published ? ' · Published ' + source.published : ''}{source.author ? ' · ' + source.author : ''}</p>
    <blockquote>{source.excerpt}</blockquote>
    {claims.map(claim => <div className="claim-status" key={claim.claim}><Badge status={claim.result}/><div><strong>{claim.statement}</strong><p>{claim.reason}</p></div></div>)}
  </div></details>
}

function Evidence({ project }: { project: Detail }) {
  const sources = project.artifacts.sources ?? []
  const claims = project.artifacts.verification?.results ?? []
  const preliminary = claims.length ? [] : project.artifacts.analysis?.claims ?? []
  return <div className="stack"><section className="panel"><div className="section-title"><div><h2>Collected evidence</h2>
    <p>{sources.length} {sources.length === 1 ? 'source' : 'sources'} with excerpts and claim relationships</p></div><BookOpen size={19}/></div>
    {sources.length ? sources.map(source => <SourceCard key={source.id} source={source} claims={claims.filter(claim => claim.source_id === source.id)}/>) :
      <Empty title="No evidence collected">Sources appear here after successful retrieval.</Empty>}</section>
    {preliminary.length > 0 && <section className="panel"><h2>Proposed findings</h2><ul>{preliminary.map((claim, index) =>
      <li key={index}>{claim.statement} [{claim.source_id}] · Verification pending</li>)}</ul></section>}
    {!!project.artifacts.failures?.length && <section className="panel"><h2>Retrieval issues</h2><ul>{project.artifacts.failures.map((failure, index) =>
      <li key={index}><strong>{failure.target}</strong> · {failure.reason}</li>)}</ul></section>}</div>
}

function ReportView({ report, id }: { report: Report; id: string }) {
  const exported = useMutation({ mutationFn: (format: string) => download(id, format) })
  const text = (title: string, items: string[]) => items.length > 0 && <section><h2>{title}</h2><ul>{items.map((item, index) => <li key={index}>{item}</li>)}</ul></section>
  return <article className="panel report"><div className="section-title"><div><div className="eyebrow">{report.fixture ? 'SYNTHETIC FIXTURE' : 'RESEARCH REPORT'}</div><h1>{conciseTitle(report.title)}</h1></div>
    <div className="actions">{[['pdf', 'PDF'], ['md', 'Markdown'], ['json', 'JSON']].map(([format, label]) => <button className="button"
      disabled={exported.isPending} key={format} onClick={() => exported.mutate(format)}><Download size={14}/>{label}</button>)}</div></div>
    <ErrorText error={exported.error}/>
    {text('Executive summary', report.summary)}
    <section><h2>Findings and supporting evidence</h2>
      {report.findings.length ? report.findings.map(item => <div className="finding" key={item.claim}><h3>{item.statement}
        <a className="source-id" href={'#source-' + item.source_id} onClick={() => {
          const source = document.getElementById('source-' + item.source_id)
          if (source instanceof HTMLDetailsElement) source.open = true
        }} aria-label={'Reference ' + item.source_id}>{item.source_id}</a></h3><blockquote>{item.quote}</blockquote></div>) :
        <p>No claims met the evidence and verification checks.</p>}
    </section>
    {text('Derived calculations', (report.calculations ?? []).map(item => item.description + ' [' + item.source_ids.join(', ') + ']'))}
    {text('Conclusions and inference', report.conclusions)}
    {text('Limitations', [...report.limitations, ...report.gaps, 'Model-based verification can miss errors. Inspect citations before relying on a finding.'])}
    {text('Comparisons to investigate', report.comparisons)}
    {text('Contradictions and unsupported claims', report.excluded.map(item => item.statement + ' · ' + titleCase(item.result) + ' · ' + item.reason))}
    {text('Retrieval issues', report.retrieval_failures.map(item => item.target + ' · ' + item.reason))}
    <section><h2>References</h2>{report.references.map(source => <SourceCard key={source.id} source={source}
      claims={report.findings.filter(claim => claim.source_id === source.id)}/>)}</section>
  </article>
}

function scoreValue(value: unknown) {
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (Array.isArray(value)) return value.length ? <ul>{value.map((item, index) => <li key={index}>{
    typeof item === 'string' ? item : titleCase(item.agent) + ' · ' + item.seconds + ' s'
  }</li>)}</ul> : 'None recorded'
  if (value !== null && typeof value === 'object') return <ul>{Object.entries(value).map(([key, entry]) =>
    <li key={key}>{titleCase(key)} · {typeof entry === 'boolean' ? entry ? 'Yes' : 'No' : String(entry)}</li>)}</ul>
  return String(value ?? 'Unavailable')
}

function Evaluation({ project }: { project: Detail }) {
  const client = useQueryClient()
  const run = useMutation({ mutationFn: () => request('/projects/' + project.id + '/evaluate', 'POST'),
    onSuccess: () => void client.invalidateQueries({ queryKey: ['research', project.id] }) })
  const recent = project.evaluations[0]
  const verdicts = project.artifacts.verification?.results
  return <div className="stack"><section className="panel"><div className="section-title"><div><h2>Deterministic evaluation</h2><p>{project.input.fixture ? 'Offline benchmark results' : 'Evaluation of stored live research'}</p></div>
    {project.status === 'completed' && <button className="button primary" disabled={run.isPending} onClick={() => run.mutate()}>
      <FlaskConical size={16}/>{run.isPending ? 'Evaluating…' : 'Run checks'}</button>}</div>
    <ErrorText error={run.error}/>
    {recent ? <><p className="field-note">Evaluated {new Date(recent.created_at).toLocaleString()}</p><dl className="results-grid">
      {Object.entries(recent.data).filter(([key]) => key !== 'fixture' && key !== 'method').map(([key, value]) =>
        <div key={key}><dt>{titleCase(key)}</dt><dd>{scoreValue(value)}</dd></div>)}
    </dl></> : <Empty title="No evaluation recorded">{project.status === 'completed' ? 'Run the checks to evaluate the stored report.' : 'The workspace needs a completed report before evaluation.'}</Empty>}
  </section><section className="panel"><div className="section-title"><div>
    <h2>{project.input.fixture ? 'Fixture verification outcomes' : 'Model-judged verification'}</h2>
    <p>{project.input.fixture ? 'Controlled labels from the offline verifier.' : 'Semantic judgments from the verification agent.'}</p>
  </div></div>{verdicts?.length ? <div className="actions">
    {(['supported', 'unsupported', 'contradicted'] as const).map(result => <span className="badge" key={result}>
      {titleCase(result)} · {verdicts.filter(item => item.result === result).length}</span>)}
  </div> : <p className="field-note">No claim verdicts have been recorded.</p>}</section></div>
}

export function Workspace() {
  const { id = '' } = useParams()
  const { detail, hasStream } = useDetail(id)
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const cache = useQueryClient()
  const tab = tabs.some(item => item[0] === params.get('tab')) ? params.get('tab') : 'workflow'
  const update = useMutation({
    mutationFn: ({ action, plan, title }: { action: string; plan?: Plan; title?: string }) =>
      action === 'delete' ? request('/projects/' + id, 'DELETE') :
      action === 'rename' ? request('/projects/' + id, 'PATCH', { title }) :
      request('/projects/' + id + '/actions', 'POST', { action, plan }),
    onSuccess: (_, input) => {
      void cache.invalidateQueries({ queryKey: ['projects'] })
      void cache.invalidateQueries({ queryKey: ['metrics'] })
      if (input.action === 'delete') navigate('/library')
      else void cache.invalidateQueries({ queryKey: ['research', id] })
    },
  })
  const [editing, setEditing] = useState(false)
  const [confirming, setConfirming] = useState(false)
  if (detail.isPending) return <Loading/>
  if (!detail.data) return <ErrorText error={detail.error}/>
  const project = detail.data
  const status = project.status
  const lastEvent = project.events.at(-1)
  const plan = project.artifacts.plan
  const reading = tab === 'report' && status === 'completed' && Boolean(project.artifacts.report)
  const button = (action: string, label: string, Icon: typeof Play) => <button className="button" disabled={update.isPending}
    onClick={() => update.mutate({ action })}><Icon size={15}/>{label}</button>
  return <><Link className="text-button back-link" to="/library">Research library</Link>
    {reading ? <div className="reading-status"><Badge status={status}/></div> :
      <PageHeading eyebrow={project.input.fixture ? 'OFFLINE SYNTHETIC FIXTURE' : titleCase(project.input.depth).toUpperCase() + ' RESEARCH'} title={conciseTitle(project.title)}
        action={<Badge status={status}/>}/>}
    <dl className="research-context">
      <div><dt>Objective</dt><dd>{project.input.topic}</dd></div>
      {project.input.scope && <div><dt>Scope</dt><dd>{project.input.scope}</dd></div>}
    </dl>
    <div className="workspace-controls"><div className="actions">
      {['queued', 'running'].includes(status) && !project.directive && button('pause', 'Pause', Pause)}
      {!terminal.includes(status) && project.directive !== 'cancel' && button('cancel', 'Cancel', Square)}
      {(status === 'paused' || (status === 'failed' && project.failures < 2)) && button('resume', 'Resume', Play)}
      <button className="button" aria-expanded={editing} onClick={() => setEditing(!editing)}><PenLine size={15}/> Rename</button>
      {(terminal.includes(status) || ['paused', 'awaiting_approval'].includes(status)) &&
        <button className="button" aria-expanded={confirming} onClick={() => setConfirming(!confirming)}><Trash2 size={15}/> Delete</button>}
    </div><span className="field-note">{project.directive ? titleCase(project.directive) + ' requested · waiting for checkpoint' :
      hasStream ? 'Live event stream' : terminal.includes(status) ? 'Stored session' : 'Checking for updates'}</span></div>
    {editing && <form className="panel inline-edit" onSubmit={event => {
      event.preventDefault()
      const title = String(new FormData(event.currentTarget).get('title'))
      update.mutate({ action: 'rename', title }, { onSuccess: () => setEditing(false) })
    }}><label>Project name<input name="title" defaultValue={project.title} required maxLength={240}/></label>
      <button className="button primary" disabled={update.isPending}>Save name</button></form>}
    {confirming && <div className="panel inline-edit"><p>Permanently delete this project and its research records?</p>
      <button className="button danger" disabled={update.isPending} onClick={() => update.mutate({ action: 'delete' })}>Delete permanently</button>
      <button className="button" onClick={() => setConfirming(false)}>Keep project</button></div>}
    <ErrorText error={update.error}/><ErrorText error={detail.error}/>
    {status === 'paused' && lastEvent?.kind === 'inference_paused' &&
      <p className="error" role="status">{lastEvent.data.reason}</p>}
    <nav aria-label="Research views" className="tabs">{tabs.map(([key, title, Icon]) => <button key={key}
      aria-current={tab === key ? 'page' : undefined} onClick={() => setParams(key === 'workflow' ? {} : { tab: key })}><Icon size={16}/>{title}</button>)}</nav>
    {tab === 'workflow' && <div className="workflow-layout"><div className="stack"><StageMap project={project}/>
      {status === 'awaiting_approval' && plan && <PlanEditor plan={plan} pending={update.isPending} submit={(action, edited) => update.mutate({ action, plan: edited })}/>}
      {status !== 'awaiting_approval' && plan && <details className="panel saved-plan"><summary>Research plan</summary>
        <p>{plan.scope}</p><h3>Questions</h3><ul>{plan.questions.map((line, index) => <li key={index}>{line}</li>)}</ul>
        <h3>Search queries</h3><ul>{plan.queries.map((line, index) => <li key={index}>{line}</li>)}</ul></details>}
      {status === 'completed' && <button className="button primary fit" onClick={() => setParams({ tab: 'report' })}><FileText size={16}/> Read report</button>}
      {status === 'failed' && <p className="error">The worker could not complete this session. Inspect the Observatory for recorded failures.</p>}</div>
      <section className="panel"><div className="section-title"><div><h2>Recent activity</h2><p>Events recorded by the research worker</p></div>
        <button className="text-button" onClick={() => setParams({ tab: 'trace' })}>Full trace <ArrowUpRight size={14}/></button></div>
        <Timeline events={project.events}/></section></div>}
    {tab === 'evidence' && <Evidence project={project}/>}
    {tab === 'report' && (project.artifacts.report && status === 'completed' ? <ReportView report={project.artifacts.report} id={id}/> :
      <section className="panel"><Empty title="Report unavailable">The report appears here when the workflow completes.</Empty></section>)}
    {tab === 'trace' && <Observatory project={project}/>}
    {tab === 'evaluation' && <Evaluation project={project}/>}
  </>
}

function conciseTitle(title: string) {
  const characters = Array.from(title)
  if (characters.length <= 76) return title
  const prefix = characters.slice(0, 73).join('')
  const boundary = prefix.lastIndexOf(' ')
  return boundary >= 45 ? prefix.slice(0, boundary).trimEnd() + '…' : title
}

