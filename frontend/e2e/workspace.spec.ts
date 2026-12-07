import { expect, test } from '@playwright/test'
import type { Page, Route } from '@playwright/test'
import type { Detail, Preferences } from '../src/types'

const date = '2026-12-02T12:00:00Z'
const preferences: Preferences = {
  appearance: 'light', reduced_motion: false, depth: 'quick', model: 'default',
  temperature: .15, context: 4096, output_tokens: 700, web_search: true,
}
const source = { id: 'S1', title: 'Archive lighting exercise', url: 'https://example.org/archive',
  excerpt: 'Archive Room A used 12 kWh during the measured week.', author: '', published: null,
  retrieved_at: date, fixture: true }
const claim = { claim: 1, statement: 'Archive Room A used 12 kWh', quote: source.excerpt,
  source_id: 'S1', result: 'supported' as const, quote_matches: true, reason: 'Exact excerpt' }

function respond(route: Route, data: unknown, status = 200) {
  return route.fulfill({ status, json: data, headers: {
    'Access-Control-Allow-Origin': 'http://localhost:5186',
    'Access-Control-Allow-Credentials': 'true',
    'Access-Control-Allow-Methods': 'GET, POST, PUT, OPTIONS',
    'Access-Control-Allow-Headers': 'content-type',
  } })
}

// Isolated browser contract suite. All backend responses are explicit test fixtures.
async function installApi(page: Page, signedIn = true, completed = false, objective = 'Archive lighting benchmark') {
  let authed = signedIn
  let created = completed
  let userPrefs = { ...preferences }
  const project: Detail = {
    id: 'test-project', title: objective, status: 'awaiting_approval',
    created_at: date, updated_at: date, directive: null, failures: 0,
    input: { topic: objective, depth: 'quick', scope: '', urls: [], fixture: true, model: 'default' },
    artifacts: { plan: { scope: 'Fictional archive rooms', questions: ['What was the weekly usage?'], queries: ['archive lighting'] } },
    events: [{ id: 1, kind: 'agent_completed', data: { agent: 'planning', duration: 0.01 }, created_at: date }],
    evaluations: [],
  }
  function completeProject() {
    project.status = 'completed'
    project.artifacts.sources = [source]
    project.artifacts.verification = { results: [claim] }
    project.artifacts.report = { title: project.title, fixture: true, summary: ['Fixture summary'],
      findings: [claim], excluded: [], references: [source], limitations: ['Synthetic data'],
      gaps: [], conclusions: [], retrieval_failures: [], comparisons: [] }
  }
  if (completed) completeProject()
  await page.route(url => url.origin === 'http://localhost:8000' ||
    (url.origin === 'http://localhost:5186' && url.pathname.startsWith('/api/')), async route => {
    const url = new URL(route.request().url())
    const pathname = url.origin === 'http://localhost:5186' ? url.pathname.slice(4) : url.pathname
    const method = route.request().method()
    if (method === 'OPTIONS') return respond(route, {})
    if (pathname === '/me') return authed ? respond(route, { id: 'test-owner', email: 'researcher@example.org',
      preferences: userPrefs }) : respond(route, { detail: 'Sign in to continue.' }, 401)
    if (pathname === '/auth/register') { authed = true; return respond(route, {}, 201) }
    if (pathname === '/auth/logout') { authed = false; return respond(route, { signed_out: true }) }
    if (pathname === '/settings' && method === 'PUT') {
      userPrefs = route.request().postDataJSON()
      return respond(route, userPrefs)
    }
    if (pathname === '/health') return respond(route, { database: true, worker: false, openrouter: false, search: false,
      models: { default: 'baidu/ernie-5.5-flash-preview:free', alternative: 'liquid/lfm-3-1.7b:free' }, input_byte_limit: 8192, timeout_seconds: 90 })
    if (pathname === '/benchmark') return respond(route, {
      name: 'archive-lighting-v1', objective: project.title, scope: 'Controlled synthetic text.',
      expected_sources: 1, expected_support: ['12 kWh'],
    })
    if (pathname === '/metrics') return respond(route, {
      projects: created ? { [project.status]: 1 } : {}, activity: created ? { agent_completed: 1 } : {},
    })
    if (pathname === '/projects' && method === 'POST') {
      created = true
      return respond(route, { id: project.id }, 201)
    }
    if (pathname === '/projects') return respond(route, created ? [project] : [])
    const base = '/projects/' + project.id
    if (pathname === base) return respond(route, project)
    if (pathname === base + '/events') return route.fulfill({ contentType: 'text/event-stream',
      headers: { 'Access-Control-Allow-Origin': 'http://localhost:5186', 'Access-Control-Allow-Credentials': 'true' },
      body: 'event: end\ndata: {}\n\n' })
    if (pathname === base + '/actions') {
      const updated = route.request().postDataJSON()
      expect(updated.action).toBe('approve')
      expect(updated.plan.scope).toBe('Edited synthetic scope')
      completeProject()
      return respond(route, { accepted: true })
    }
    if (pathname === base + '/export/json') return respond(route, project.artifacts.report)
    if (pathname === base + '/evaluate') {
      project.evaluations.unshift({ id: 1, created_at: date, data: { citation_validity: { valid: 1, total: 1 } } })
      return respond(route, project.evaluations[0].data)
    }
    return respond(route, { detail: 'Unknown isolated test route' }, 404)
  })
}

test('registration, project creation, plan editing, evidence, report, export and evaluation', async ({ page }) => {
  await installApi(page, false)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Welcome to Axiom' })).toBeVisible()
  if (process.env.AXIOM_CAPTURE) await page.screenshot({ path: '../docs/screenshots/sign-in.png' })
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email address').fill('researcher@example.org')
  await page.getByLabel('Password').fill('a-good-test-password')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await page.getByRole('link', { name: 'New research' }).click()
  await expect(page.getByRole('heading', { name: 'New research' })).toBeVisible()
  const objectiveField = page.getByLabel('Research objective')
  await objectiveField.pressSequentially('Archive lighting benchmark')
  await expect(objectiveField).toHaveValue('Archive lighting benchmark')
  await page.getByRole('button', { name: 'Generate plan' }).click()
  await expect(page.getByRole('heading', { name: 'Review the research plan' })).toBeVisible()
  if (process.env.AXIOM_CAPTURE) await page.screenshot({ path: '../docs/screenshots/workspace-approval.png', fullPage: true })
  await page.getByLabel('Scope', { exact: true }).fill('Edited synthetic scope')
  await page.getByRole('button', { name: 'Approve plan' }).click()
  await expect(page.getByRole('button', { name: 'Read report' })).toBeVisible()
  await page.getByRole('button', { name: 'Evidence', exact: true }).click()
  await page.getByText('Archive lighting exercise', { exact: true }).click()
  await expect(page.getByText(source.excerpt, { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Report', exact: true }).click()
  await page.getByRole('link', { name: 'Reference S1' }).click()
  await expect(page.locator('#source-S1')).toHaveAttribute('open', '')
  const mastheadBottom = await page.locator('.masthead').evaluate(element => element.getBoundingClientRect().bottom)
  expect(await page.locator('#source-S1').evaluate(element => element.getBoundingClientRect().top)).toBeGreaterThan(mastheadBottom)
  const downloaded = page.waitForEvent('download')
  await page.getByRole('button', { name: 'JSON', exact: true }).click()
  expect((await downloaded).suggestedFilename()).toBe('axiom-test-project.json')
  await page.getByRole('button', { name: 'Evaluation', exact: true }).click()
  await page.getByRole('button', { name: 'Run checks' }).click()
  await expect(page.getByText('Citation validity')).toBeVisible()
  await page.reload()
  await expect(page.getByText('Citation validity')).toBeVisible()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/sign-in$/)
  await expect(page.getByRole('heading', { name: 'Welcome to Axiom' })).toBeVisible()
  await page.goBack()
  await expect(page.getByRole('heading', { name: 'Welcome to Axiom' })).toBeVisible()
  await page.goto('/research/test-project')
  await expect(page.getByRole('heading', { name: 'Welcome to Axiom' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toHaveCount(0)
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toHaveCount(0)
})

test('a long research objective remains readable beneath a concise heading', async ({ page }) => {
  const objective = 'Compare how three municipal archives measure lighting energy use over a full year and identify which public records document their adoption of more efficient lighting.'
  await installApi(page, true, true, objective)
  for (const path of ['/research/test-project', '/research/test-project?tab=report']) {
    await page.goto(path)
    const heading = page.getByRole('heading', { level: 1 })
    await expect(heading).toBeVisible()
    expect(Array.from(await heading.innerText()).length).toBeLessThanOrEqual(76)
    await expect(page.getByText(objective, { exact: false })).toBeVisible()
  }
})

async function selectChoice(page: Page, label: string, option: string) {
  await page.getByRole('combobox', { name: label, exact: true }).click()
  await page.getByRole('option', { name: option, exact: true }).click()
}

test('command center submits a research objective and selected depth', async ({ page }) => {
  await installApi(page)
  await page.goto('/')
  const composer = page.locator('.command-composer')
  await composer.getByLabel('Research objective').fill('How do archive rooms measure energy use?')
  await selectChoice(page, 'Research depth', 'Standard depth')
  await composer.getByRole('link', { name: 'More options' }).click()
  await expect(page.getByLabel('Research objective')).toHaveValue('How do archive rooms measure energy use?')
  await expect(page.getByRole('radio', { name: /Standard/ })).toBeChecked()
  await page.getByRole('link', { name: 'Overview', exact: true }).click()
  await composer.getByLabel('Research objective').fill('How do archive rooms measure energy use?')
  await selectChoice(page, 'Research depth', 'Standard depth')
  const submitted = page.waitForRequest(candidate => candidate.url().endsWith('/projects') && candidate.method() === 'POST')
  await composer.getByRole('button', { name: 'Generate plan' }).click()
  expect((await submitted).postDataJSON()).toEqual({
    topic: 'How do archive rooms measure energy use?', depth: 'standard', web_search: true,
  })
  await expect(page.getByRole('heading', { name: 'Review the research plan' })).toBeVisible()
})

test('all research views render in light and dark modes', async ({ page }) => {
  test.setTimeout(90000)
  await installApi(page, true, true)
  const routes = [
    ['/', 'Overview'], ['/new', 'New research'], ['/library', 'Research library'],
    ['/observatory', 'Agent observatory'], ['/evaluation', 'Evaluation lab'], ['/settings', 'Settings'],
    ['/research/test-project', 'Agent workflow'], ['/research/test-project?tab=evidence', 'Collected evidence'],
    ['/research/test-project?tab=report', 'Findings and supporting evidence'],
    ['/research/test-project?tab=trace', 'Execution trace'],
    ['/research/test-project?tab=evaluation', 'Deterministic evaluation'],
  ] as const
  for (const theme of ['light', 'dark']) {
    await page.goto('/settings')
    await selectChoice(page, 'Appearance', theme === 'light' ? 'Light' : 'Dark')
    await page.getByRole('button', { name: 'Save preferences' }).click()
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
    for (const [index, [path, title]] of routes.entries()) {
      await page.goto(path)
      await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible()
      await expect(page.getByRole('status').filter({ hasText: 'Loading workspace' })).toHaveCount(0)
      if (title === 'Execution trace') await expect(page.locator('.recharts-surface')).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1440)
      if (process.env.AXIOM_CAPTURE) {
        await page.screenshot({ path: 'test-results/redesign-v2/' + theme + '-' + index + '.png', fullPage: true })
        if (theme === 'light' && index === 0) {
          await page.screenshot({ path: '../docs/screenshots/overview-light.png', fullPage: true })
        }
      }
    }
  }
})

test('the header theme switch stays inside the workspace and the sign-in card stays white', async ({ page }) => {
  await installApi(page)
  await page.goto('/')
  await expect(page.locator('html')).toHaveCSS('background-color', 'rgb(247, 245, 248)')
  await expect(page.locator('.command-composer')).toHaveCSS('background-color', 'rgb(255, 255, 255)')
  await page.getByRole('button', { name: 'Dark mode' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.reload()
  await expect(page.getByRole('button', { name: 'Light mode' })).toBeVisible()
  await page.setViewportSize({ width: 320, height: 720 })
  await page.getByRole('button', { name: 'Light mode' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  expect(await page.locator('.masthead').evaluate(header => header.scrollWidth)).toBeLessThanOrEqual(320)
  await installApi(page, false)
  await page.emulateMedia({ colorScheme: 'dark' })
  await page.goto('/sign-in')
  await expect(page.getByRole('heading', { name: 'Welcome to Axiom' })).toBeVisible()
  await expect(page.locator('.auth-scene')).toHaveCSS('background-color', 'rgb(38, 30, 43)')
  await expect(page.locator('.auth-entry')).toHaveCSS('background-color', 'rgb(255, 255, 255)')
  await expect(page.getByRole('button', { name: /^(Light|Dark) mode$/ })).toHaveCount(0)
})

test('mobile navigation, persistent dark appearance, and reduced motion', async ({ page }) => {
  await installApi(page)
  await page.setViewportSize({ width: 375, height: 812 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused()
  await page.getByRole('button', { name: 'Open navigation' }).click()
  await page.getByRole('link', { name: 'Settings' }).click()
  await selectChoice(page, 'Appearance', 'Dark')
  await page.getByLabel('Reduce workspace animation').check()
  await page.getByRole('button', { name: 'Save preferences' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-reduce', 'true')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  await page.getByRole('button', { name: 'Open navigation' }).click()
  await page.getByRole('link', { name: 'Overview' }).click()
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  expect(await page.locator('.flow-workspace .flow-pulse').first().evaluate(element => getComputedStyle(element).animationName)).toBe('none')
  if (process.env.AXIOM_CAPTURE) await page.screenshot({ path: '../docs/screenshots/overview-dark-mobile.png', fullPage: true })
})

test('select supports keyboard focus and scrolling keeps its gutter', async ({ page }) => {
  await installApi(page, true, true)
  await page.setViewportSize({ width: 390, height: 560 })
  await page.goto('/settings')
  const trigger = page.getByRole('combobox', { name: 'Appearance', exact: true })
  await trigger.focus()
  const width = await page.evaluate(() => document.documentElement.clientWidth)
  await page.keyboard.press('Space')
  await expect(page.getByRole('option', { name: 'Light', exact: true })).toBeFocused()
  expect(await page.evaluate(() => document.documentElement.clientWidth)).toBe(width)
  await page.keyboard.press('ArrowDown')
  await expect(page.getByRole('option', { name: 'Dark', exact: true })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(trigger).toContainText('Dark')
  await expect(trigger).toBeFocused()
  const thumb = () => page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--scroll-thumb').trim())
  await page.evaluate(() => window.scrollTo(0, 180))
  await expect(page.locator('html')).toHaveAttribute('data-scrolling', 'true')
  await expect.poll(thumb).not.toBe('rgba(0, 0, 0, 0)')
  expect(await page.evaluate(() => document.documentElement.clientWidth)).toBe(width)
  await expect(page.locator('html')).not.toHaveAttribute('data-scrolling', 'true')
  await expect.poll(thumb).toBe('rgba(0, 0, 0, 0)')
})

test('desktop overview renders without horizontal overflow and profiles ambient motion', async ({ page }) => {
  await installApi(page)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await expect(page.getByText('Your workspace is ready')).toBeVisible()
  await page.waitForTimeout(350) // Sample steady-state ambient motion after the page entrance.
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Performance.enable')
  const before = await cdp.send('Performance.getMetrics')
  const frames = await page.evaluate(() => new Promise<{ frames: number; worstMs: number; signalMoved: boolean }>(resolve => {
    const deltas: number[] = []
    const signal = document.querySelector('.flow-workspace .flow-pulse')!
    const initialPosition = getComputedStyle(signal).transform
    let previous = 0
    const sample = (now: number) => {
      if (previous) deltas.push(now - previous)
      previous = now
      if (deltas.length === 30) resolve({ frames: deltas.length, worstMs: Math.max(...deltas),
        signalMoved: getComputedStyle(signal).transform !== initialPosition })
      else requestAnimationFrame(sample)
    }
    requestAnimationFrame(sample)
  }))
  const after = await cdp.send('Performance.getMetrics')
  const metric = (sample: typeof after, name: string) => sample.metrics.find(entry => entry.name === name)?.value ?? 0
  console.log('Overview motion profile', { ...frames, layouts: metric(after, 'LayoutCount') - metric(before, 'LayoutCount') })
  expect(frames.frames).toBe(30)
  expect(frames.signalMoved).toBe(true)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1440)
})


test('shows backend connection and retry feedback on the sign-in page', async ({ page }) => {
  let completeFirstRequest!: () => void
  const firstRequest = new Promise<void>(resolve => { completeFirstRequest = resolve })
  let requests = 0
  await page.route('**/me', async route => {
    requests += 1
    if (requests === 1) await firstRequest
    if (requests <= 2) return respond(route, { detail: 'Backend unavailable' }, 503)
    return respond(route, { detail: 'Sign in to continue.' }, 401)
  })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Welcome to Axiom' })).toBeVisible()
  await expect(page.getByRole('status')).toContainText('Connecting to the research backend')
  await expect(page.getByLabel('Email address')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeDisabled()
  completeFirstRequest()
  await expect(page.getByRole('alert')).toHaveText('Backend unavailable')
  await expect(page.getByLabel('Email address')).toBeVisible()
  await page.getByRole('button', { name: 'Retry connection' }).click()
  await expect(page.getByRole('heading', { name: 'Welcome to Axiom' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeEnabled()
})

test('refreshing and navigating preserve an active browser session', async ({ page }) => {
  await installApi(page)
  let completeSessionCheck!: () => void
  const sessionCheck = new Promise<void>(resolve => { completeSessionCheck = resolve })
  await page.route('**/me', async route => {
    await sessionCheck
    await route.fallback()
  })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Welcome to Axiom' })).toBeVisible()
  await expect(page.getByRole('status')).toContainText('Connecting to the research backend')
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toHaveCount(0)
  completeSessionCheck()
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await expect(page.getByLabel('Email address')).toHaveCount(0)
  await page.getByRole('link', { name: 'Research library' }).click()
  await expect(page.getByRole('heading', { name: 'Research library' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Research library' })).toBeVisible()
})

for (const expired of [false, true]) {
  test(`blocks private research for a ${expired ? 'returning user with an expired session' : 'fresh visitor'}`, async ({ page }) => {
    await installApi(page, expired, true)
    const privateRequests: string[] = []
    page.on('request', request => {
      if (/\/projects(?:\/|$)/.test(new URL(request.url()).pathname)) privateRequests.push(request.url())
    })
    if (expired) {
      await page.goto('/research/test-project')
      await expect(page.getByRole('heading', { name: 'Archive lighting benchmark' })).toBeVisible()
      await page.route('**/me', route => respond(route, { detail: 'Your session has expired.' }, 401))
      privateRequests.length = 0
      await page.reload()
    } else {
      await page.goto('/research/test-project')
    }
    await expect(page.getByRole('heading', { name: 'Welcome to Axiom' })).toBeVisible()
    await expect(page.getByRole('navigation', { name: 'Main navigation' })).toHaveCount(0)
    await expect(page.getByRole('heading', { name: 'Archive lighting benchmark' })).toHaveCount(0)
    expect(privateRequests).toEqual([])
  })
}
