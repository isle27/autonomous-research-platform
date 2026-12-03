import { ArrowUpRight, Circle, Orbit } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'
import type { Project } from './types'

export function Brand() {
  return <span className="brand"><img src={import.meta.env.BASE_URL + 'axiom-symbol.svg'} width="32" height="32" alt=""/>
    <span>Axiom<span className="brand-sub"> Research</span></span></span>
}

export function useVisible<T extends Element>() {
  const ref = useRef<T>(null)
  useEffect(() => {
    const element = ref.current
    if (!element || !('IntersectionObserver' in window)) return
    const observer = new IntersectionObserver(([entry]) => {
      element.setAttribute('data-offscreen', String(!entry.isIntersecting))
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return ref
}

export function FlowField({ variant }: { variant: 'auth' | 'workspace' }) {
  const ref = useVisible<HTMLDivElement>()
  return <div ref={ref} className={'flow-field flow-' + variant} aria-hidden="true">
    <div className="flow-layer flow-layer-base"><svg viewBox="0 0 720 300" preserveAspectRatio="none" focusable="false" fill="currentColor">
      <path d="M24 218C123 214 145 88 250 77c98-10 128 68 222 64 87-4 129-93 224-90-96 18-130 113-223 120-98 8-138-63-218-52C148 133 118 234 24 218Z"/>
      <path d="M32 100c113-39 146 112 249 113 97 1 143-103 242-118 74-11 105 11 163 7-62 20-104-1-160 17-89 26-143 127-249 117C161 226 141 96 32 100Z" opacity=".52"/>
    </svg></div>
    <div className="flow-layer flow-layer-vein"><svg viewBox="0 0 720 300" preserveAspectRatio="none" focusable="false" fill="currentColor">
      <path d="M38 216c101-16 125-112 218-118 88-5 136 64 217 51 85-14 144-93 205-95-72 19-118 93-201 107-89 15-135-53-218-46-94 7-126 91-221 101Z"/>
      <path d="M135 150c44 46 84 68 144 70 84 1 126-73 198-101-67 42-99 120-198 114-58-3-107-30-144-83Z" opacity=".62"/>
    </svg></div>
    <span className="flow-pulse"/><span className="flow-pulse flow-pulse-follow"/>
  </div>
}

export function PageHeading({ eyebrow, title, children, action }: { eyebrow: string; title: string; children?: ReactNode; action?: ReactNode }) {
  return <header className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1>{children && <p>{children}</p>}</div>{action}</header>
}
export function titleCase(value: string) {
  return value.replaceAll('_', ' ').replace(/^./, letter => letter.toUpperCase())
}
export function Badge({ status }: { status: string }) {
  return <span className={'badge ' + status}><Circle size={7} fill="currentColor"/>{titleCase(status)}</span>
}
export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return <div className="empty"><span className="empty-icon"><Orbit size={20}/></span><strong>{title}</strong><p>{children}</p></div>
}
export function ErrorText({ error }: { error: unknown }) {
  return error ? <p className="error" role="alert">{error instanceof Error ? error.message : 'An unexpected error occurred.'}</p> : null
}
export function Loading() {
  return <div className="loading" role="status"><span/> Loading workspace</div>
}
export function ProjectRow({ project }: { project: Project }) {
  return <Link className="project-row" to={'/research/' + project.id}>
    <span className="row-icon"><Orbit size={17}/></span><div><strong>{project.title}</strong>
      <small>{project.input.fixture ? 'Offline fixture' : titleCase(project.input.depth) + ' research'} · {new Date(project.updated_at).toLocaleDateString()}</small></div>
    <Badge status={project.status}/><ArrowUpRight className="row-arrow" size={16}/>
  </Link>
}

