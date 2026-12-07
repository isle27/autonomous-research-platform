import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, BookOpen, FlaskConical, House, LogOut, Menu, Moon, Plus, Settings, Sun, X } from 'lucide-react'
import { domAnimation, LazyMotion, m, MotionConfig, useReducedMotion } from 'motion/react'
import { ApiError, DESIGN_PREVIEW, request } from './api'
import { Brand, ErrorText, FlowField } from './ui'
import { Dashboard, Library, NewResearch, SettingsPage, Laboratory } from './pages'
import { Workspace } from './workspace'
import type { Account } from './types'
import './styles.css'

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 4000 } } })
const nav = [
  ['/', 'Overview', House], ['/new', 'New research', Plus], ['/library', 'Research library', BookOpen],
  ['/observatory', 'Agent observatory', Activity], ['/evaluation', 'Evaluation lab', FlaskConical],
  ['/settings', 'Settings', Settings],
] as const

function ThemeButton({ dark, pending, onToggle }: { dark: boolean; pending: boolean; onToggle: () => void }) {
  const Icon = dark ? Sun : Moon
  return <button type="button" className="theme-toggle" onClick={onToggle} disabled={pending}>
    <Icon size={16} aria-hidden="true"/><span>{dark ? 'Light mode' : 'Dark mode'}</span>
  </button>
}

function Authentication({ onSuccess, connecting, offline, connectionError, onRetry }: {
  onSuccess: () => Promise<void>
  connecting: boolean
  offline: boolean
  connectionError: unknown
  onRetry: () => void
}) {
  const [register, setRegister] = useState(false)
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  return <main className="auth-scene">
    <header><Brand/></header>
    <FlowField variant="auth"/>
    <section className="auth-entry"><div className="auth-inner">
      {DESIGN_PREVIEW && <a className="text-button" href="/">Back to design preview</a>}
      <h1>{register ? 'Create your account' : 'Welcome to Axiom'}</h1>
      <p>{register ? 'Open a private research workspace.' : 'Sign in to access your research workspace.'}</p>
      {offline ? <p className="field-note" role="status">Waiting for an internet connection.</p> :
        connecting ? <p className="field-note" role="status">Connecting to the research backend. After inactivity, this can take about a minute.</p> :
          Boolean(connectionError) && <><ErrorText error={connectionError}/>
            <button className="text-button" onClick={onRetry}>Retry connection</button></>}
      <form onSubmit={async event => {
        event.preventDefault()
        if (connecting || offline || connectionError) return
        const form = new FormData(event.currentTarget)
        setBusy(true); setError(undefined)
        try {
          await request('/auth/' + (register ? 'register' : 'login'), 'POST',
            { email: form.get('email'), password: form.get('password') })
          await onSuccess()
        } catch (err) { setError(err) } finally { setBusy(false) }
      }}>
        <label>Email address<input type="email" name="email" required autoComplete="email" placeholder="you@example.com"/></label>
        <label>Password<input type="password" name="password" required minLength={10} maxLength={128}
          autoComplete={register ? 'new-password' : 'current-password'} placeholder="At least 10 characters"/></label>
        <ErrorText error={error}/>
        <button className="button primary" disabled={busy || connecting || offline || Boolean(connectionError)}>{busy ? 'Connecting…' : register ? 'Create account' : 'Sign in'}</button>
      </form>
      <p className="auth-switch">{register ? 'Already have an account?' : 'New to Axiom?'} <button className="text-button" onClick={() => { setRegister(!register); setError(undefined) }}>{register ? 'Sign in' : 'Create an account'}</button></p>
    </div></section>
  </main>
}

function App() {
  const client = useQueryClient()
  const account = useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      try {
        return await request<Account>('/me')
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null
        throw error
      }
    },
    retry: (attempt, error) => attempt < 1 &&
      (!(error instanceof ApiError) || [502, 503, 504].includes(error.status)),
    retryDelay: 2000,
  })
  const currentAccount = account.data
  const authState = currentAccount === undefined ? 'checking' : currentAccount === null ? 'unauthenticated' : 'authenticated'
  useEffect(() => {
    if (authState === 'unauthenticated') {
      client.removeQueries({ predicate: query => query.queryKey[0] !== 'me' })
      client.getMutationCache().clear()
    }
  }, [authState, client])
  const location = useLocation()
  const navigate = useNavigate()
  const [menu, setMenu] = useState(false)
  const [error, setError] = useState<unknown>()
  const [signingOut, setSigningOut] = useState(false)
  const [savingTheme, setSavingTheme] = useState(false)
  const [systemDark, setSystemDark] = useState(() => window.matchMedia('(prefers-color-scheme: dark)').matches)
  const prefs = account.data?.preferences
  const appearance = prefs?.appearance
  const dark = appearance === 'dark' || (appearance !== 'light' && systemDark)
  const systemReduce = useReducedMotion()
  const reduce = Boolean(prefs?.reduced_motion || systemReduce)
  useEffect(() => {
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const sync = () => setSystemDark(media.matches)
    media.addEventListener('change', sync)
    return () => media.removeEventListener('change', sync)
  }, [])
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    document.documentElement.dataset.reduce = String(Boolean(prefs?.reduced_motion))
  }, [dark, prefs?.reduced_motion])
  useEffect(() => {
    const sync = () => { document.documentElement.dataset.hidden = String(document.hidden) }
    sync()
    document.addEventListener('visibilitychange', sync)
    return () => document.removeEventListener('visibilitychange', sync)
  }, [])
  useEffect(() => { window.scrollTo(0, 0) }, [location.pathname])
  useEffect(() => {
    const timers = new Map<HTMLElement, number>()
    const reveal = (event: Event) => {
      const root = document.documentElement
      const target = event.target instanceof HTMLElement && event.target !== document.body ? event.target : root
      const pending = timers.get(target)
      if (pending !== undefined) window.clearTimeout(pending)
      else target.dataset.scrolling = 'true'
      timers.set(target, window.setTimeout(() => {
        delete target.dataset.scrolling
        timers.delete(target)
      }, 700))
    }
    window.addEventListener('scroll', reveal, { passive: true, capture: true })
    return () => {
      window.removeEventListener('scroll', reveal, true)
      for (const [target, timer] of timers) {
        window.clearTimeout(timer)
        delete target.dataset.scrolling
      }
    }
  }, [])
  useEffect(() => {
    if (!menu) return
    const close = (event: KeyboardEvent) => { if (event.key === 'Escape') setMenu(false) }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [menu])
  const themeControl = <ThemeButton dark={dark} pending={savingTheme} onToggle={async () => {
    if (!account.data) return
    const next = dark ? 'light' : 'dark'
    setSavingTheme(true)
    setError(undefined)
    const preferences = { ...account.data.preferences, appearance: next } as const
    try {
      await request('/settings', 'PUT', preferences)
      client.setQueryData<Account | null>(['me'], previous => previous ? { ...previous, preferences } : previous)
    } catch (err) { setError(err) } finally { setSavingTheme(false) }
  }}/>
  if (!currentAccount) {
    return <Authentication
      connecting={currentAccount === undefined && account.isFetching}
      offline={currentAccount === undefined && account.isPaused}
      connectionError={currentAccount === undefined ? account.error : undefined}
      onRetry={() => void account.refetch()}
      onSuccess={async () => {
        const result = await account.refetch()
        if (result.error) throw result.error
        if (!result.data) throw new Error('The session could not be established. Please sign in again.')
        if (location.pathname === '/sign-in') navigate('/', { replace: true })
      }}/>
  }
  return <MotionConfig reducedMotion={reduce ? 'always' : 'user'}><LazyMotion features={domAnimation}>
    <a className="skip" href="#main">Skip to content</a><div className="shell">
      <header className={'masthead ' + (menu ? 'open' : '')}>
        <Link to="/" className="brand-link" onClick={() => setMenu(false)}><Brand/></Link>
        <nav id="main-navigation" aria-label="Main navigation">{nav.filter(([path]) => path !== '/new').map(([path, name, Icon]) =>
          <NavLink key={path} to={path} end={path === '/'} onClick={() => setMenu(false)}><Icon size={15}/>{name}</NavLink>
        )}</nav>
        <div className="profile">{themeControl}<div className="avatar">{currentAccount.email.slice(0, 2).toUpperCase()}</div>
          <button className="icon-button" title="Sign out" aria-label="Sign out" disabled={signingOut} onClick={async () => {
            setSigningOut(true)
            try {
              await request('/auth/logout', 'POST')
              await client.cancelQueries()
              client.setQueryData(['me'], null)
              client.removeQueries({ predicate: query => query.queryKey[0] !== 'me' })
              client.getMutationCache().clear()
              navigate('/sign-in', { replace: true })
              setMenu(false)
            } catch (err) { setError(err) } finally { setSigningOut(false) }
          }}><LogOut size={16}/></button>
        </div>
        <button className="icon-button menu-toggle" aria-label={menu ? 'Close navigation' : 'Open navigation'}
          aria-controls="main-navigation" aria-expanded={menu} onClick={() => setMenu(!menu)}>{menu ? <X size={22}/> : <Menu size={22}/>}</button>
      </header>
      <div className="main-column">
        <FlowField variant="workspace"/>
        <div className="wayfinding">
          <Link className="button primary" to="/new"><Plus size={16}/>New research</Link>
        </div>
        {DESIGN_PREVIEW && <div className="preview-note"><span>Design preview · synthetic sample</span><a className="text-button" href="/?sign-in">View sign-in</a></div>}
        <main id="main" tabIndex={-1}>
          <ErrorText error={error}/>
          <m.div key={location.pathname} className="content" initial={reduce ? false : { opacity: .85, y: 4 }}
            animate={{ opacity: 1, y: 0 }} transition={{ duration: reduce ? 0 : .18 }}>
            <Routes>
              <Route path="/" element={<Dashboard preferences={currentAccount.preferences}/>}/>
              <Route path="/new" element={<NewResearch preferences={currentAccount.preferences}/>}/>
              <Route path="/library" element={<Library/>}/>
              <Route path="/research/:id" element={<Workspace/>}/>
              <Route path="/observatory" element={<Library mode="observatory"/>}/>
              <Route path="/evaluation" element={<Laboratory/>}/>
              <Route path="/settings" element={<SettingsPage preferences={currentAccount.preferences}/>}/>
              <Route path="*" element={<Navigate to="/" replace/>}/>
            </Routes>
          </m.div>
        </main>
      </div>
    </div>
  </LazyMotion></MotionConfig>
}

createRoot(document.getElementById('root')!).render(<StrictMode><QueryClientProvider client={queryClient}>
  <BrowserRouter><App/></BrowserRouter>
</QueryClientProvider></StrictMode>)

