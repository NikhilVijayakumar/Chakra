import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterAll, describe, expect, it } from 'vitest'
import { IPC, MAX_TABS } from '../shared/contract'
import type { TabsState } from '../shared/contract'
import { discoverApps, registerAppHost, resolveAsset } from './appHost'
import { closeConnection } from './connection'
import { installNodeLauncher, writeCli } from './testCli'

installNodeLauncher()
afterAll(() => closeConnection())

const root = mkdtempSync(join(tmpdir(), 'chakra-apps-'))
const install = (dir: string, manifest: object | string | null, files: Record<string, string> = { 'index.html': '<html/>' }): string => {
  const d = join(root, dir)
  mkdirSync(d, { recursive: true })
  for (const [f, body] of Object.entries(files)) writeFileSync(join(d, f), body)
  if (manifest !== null) writeFileSync(join(d, 'chakra-app.json'), typeof manifest === 'string' ? manifest : JSON.stringify(manifest))
  return d
}

describe('discoverApps', () => {
  it('lists valid apps by name and ignores bad manifests, missing entries and duplicate names', () => {
    install('rita', { name: 'Rita', version: '1.0.0' })
    install('mula', { name: 'Mula', entry: 'main.html' }, { 'main.html': '<html/>' })
    install('nomanifest', null)
    install('badjson', '{nope')
    install('badname', { name: '  ' })
    install('noentry', { name: 'Gone', entry: 'missing.html' })
    install('zdupe', { name: 'rita' })
    expect(discoverApps(root).map((a) => `${a.slug}:${a.name}`)).toEqual(['mula:Mula', 'rita:Rita'])
    expect(discoverApps(join(root, 'absent'))).toEqual([])
  })
})

describe('about info', () => {
  it("reads description, overview and icon from the app's about folder, and ignores paths that leave it", () => {
    const dir = install('about-app', { name: 'About App', version: '1.2.3' })
    mkdirSync(join(dir, 'about'))
    writeFileSync(join(dir, 'about', 'about.json'), JSON.stringify({ description: ' Does things. ', icon: 'icon.svg' }))
    writeFileSync(join(dir, 'about', 'overview.md'), '# Overview\n\nLong text.')
    writeFileSync(join(dir, 'about', 'icon.svg'), '<svg xmlns="http://www.w3.org/2000/svg"/>')
    const app = discoverApps(root).find((a) => a.name === 'About App')!
    expect(app).toMatchObject({ description: 'Does things.', overview: '# Overview\n\nLong text.', version: '1.2.3' })
    expect(app.icon).toMatch(/^data:image\/svg\+xml;base64,/)
    writeFileSync(join(dir, 'about', 'about.json'), JSON.stringify({ description: 'x', overview: '../index.html', icon: '../index.html' }))
    expect(discoverApps(root).find((a) => a.name === 'About App')).toMatchObject({ description: 'x', overview: '', icon: null })
  })
})

describe('resolveAsset', () => {
  it('serves files inside the app folder only', () => {
    const dir = install('safe', { name: 'Safe' }, { 'index.html': 'x', 'a.js': 'y' })
    writeFileSync(join(root, 'secret.txt'), 'no')
    expect(resolveAsset({ dir }, '/a.js')).toBe(join(dir, 'a.js'))
    for (const bad of ['/../secret.txt', '/%2e%2e/secret.txt', '/..%2fsecret.txt', '/missing.js', '/%E0%A4%A']) expect(resolveAsset({ dir }, bad)).toBeNull()
  })
})

describe('registerAppHost', () => {
  const setup = (apps: { id: string; name: string }[]) => {
    const dir = mkdtempSync(join(tmpdir(), 'chakra-host-'))
    const cli = writeCli(dir, 'cli', `if(q.action==='app.list')return ok({apps:${JSON.stringify(apps)}});ok({})`)
    const appsDir = join(root, 'host-apps-' + Math.random().toString(36).slice(2))
    mkdirSync(appsDir)
    const extra = Array.from({ length: MAX_TABS + 1 }, (_, i) => `Extra${i}`)
    for (const name of ['Rita', 'Mula', 'Arpana', ...extra]) { // installed apps carry a name only; their ids come from the sheet
      const dir = name.toLowerCase()
      mkdirSync(join(appsDir, dir)); writeFileSync(join(appsDir, dir, 'index.html'), '<html/>')
      writeFileSync(join(appsDir, dir, 'chakra-app.json'), JSON.stringify({ name }))
    }
    const h: Record<string, (e: unknown, ...a: any[]) => any> = {}
    const opened: string[] = []
    const removed: number[] = []
    const shown: (number | null)[] = []
    const published: TabsState[] = []
    let next = 42
    const host = registerAppHost({
      ipc: { handle: (c, f) => { h[c] = f } }, appsDir, hostAppName: 'Chakra', cliPath: async () => cli,
      views: { add: (app) => { opened.push(app.name); return next++ }, show: (id) => { shown.push(id) }, remove: (id) => { removed.push(id) }, publish: (s) => { published.push(s) } }
    })
    return { h, host, opened, removed, shown, published }
  }
  const user = { id: 'EMP1', email: 'a@b.c', name: 'A', role: null }

  it('lists only apps that are both granted in the sheet and installed', async () => {
    const { h } = setup([{ id: 'APP003', name: 'Rita' }, { id: 'APP099', name: 'Ghost' }]) // Ghost granted but not installed; Mula/Arpana installed but not granted
    expect((await h[IPC.appsList]({}, 'EMP1')).data).toEqual([{ id: 'APP003', name: 'Rita', version: '', description: '', overview: '', icon: null }])
    expect((await h[IPC.appsList]({}, 5)).error.code).toBe('invalid_request')
  })
  it('opens a granted app, re-checks access in main, and records the session', async () => {
    const { h, host, opened } = setup([{ id: 'APP003', name: 'Rita' }])
    expect((await h[IPC.appsOpen]({}, 'APP008', user)).error.code).toBe('app_access_denied')
    expect((await h[IPC.appsOpen]({}, 'APP003', user)).data).toEqual({ opened: true })
    expect(opened).toEqual(['Rita'])
    expect(host.appIdFor({ id: 42 })).toBe('APP003')
    expect(host.sessionFor({ id: 42 }).user).toEqual(user)
    expect(host.appIdFor({ id: 7 })).toBe('') // the host's own window is named, not numbered
    expect(await h[IPC.session]({ sender: { id: 42 } })).toMatchObject({ appId: 'APP003' })
  })

  const grants = [{ id: 'APP003', name: 'Rita' }, { id: 'APP008', name: 'Mula' }, { id: 'APP011', name: 'Arpana' }]
  it('shows an already open app instead of opening it twice', async () => {
    const { h, opened, shown } = setup(grants)
    await h[IPC.appsOpen]({}, 'APP003', user)
    await h[IPC.appsOpen]({}, 'APP008', user)
    await h[IPC.appsOpen]({}, 'APP003', user)
    expect(opened).toEqual(['Rita', 'Mula'])
    expect((await h[IPC.tabsState]({})).active).toBe('APP003')
    expect(shown.at(-1)).toBe(42)
  })
  it('closing a tab destroys its view, forgets its session and moves to the tab on its left, then the launcher', async () => {
    const { h, host, removed, published } = setup(grants)
    for (const id of ['APP003', 'APP008', 'APP011']) await h[IPC.appsOpen]({}, id, user)
    expect((await h[IPC.tabsClose]({}, 'APP011')).data).toEqual({ tabs: [{ id: 'APP003', name: 'Rita' }, { id: 'APP008', name: 'Mula' }], active: 'APP008' })
    expect(removed).toEqual([44])
    expect(host.appIdFor({ id: 44 })).toBe('')
    await h[IPC.tabsClose]({}, 'APP003')
    expect((await h[IPC.tabsClose]({}, 'APP008')).data).toEqual({ tabs: [], active: null })
    expect(published.at(-1)?.active).toBeNull()
    expect((await h[IPC.tabsActivate]({}, 'APP003')).error.code).toBe('not_found')
  })
  it('switches to the launcher and closes everything on sign out', async () => {
    const { h, removed } = setup(grants)
    await h[IPC.appsOpen]({}, 'APP003', user)
    await h[IPC.appsOpen]({}, 'APP008', user)
    expect((await h[IPC.tabsActivate]({}, null)).data.active).toBeNull()
    expect((await h[IPC.tabsCloseAll]({})).data.tabs).toEqual([])
    expect(removed).toEqual([42, 43])
  })
  it('refuses tab and launcher calls from an embedded app', async () => {
    const { h } = setup(grants)
    await h[IPC.appsOpen]({}, 'APP003', user)
    const fromApp = { sender: { id: 42 } }
    for (const [c, ...a] of [[IPC.tabsClose, 'APP003'], [IPC.tabsCloseAll], [IPC.tabsState], [IPC.tabsActivate, null], [IPC.appsList, 'EMP1'], [IPC.appsOpen, 'APP008', user]] as [string, ...unknown[]][]) {
      expect((await h[c](fromApp, ...a)).error.code).toBe('forbidden')
    }
  })
  it('caps the number of open tabs', async () => {
    const ids = Array.from({ length: MAX_TABS + 1 }, (_, i) => `APPX${i}`).slice(0, MAX_TABS + 1)
    const { h, opened } = setup(ids.map((id, i) => ({ id, name: `Extra${i}` })))
    for (const id of ids.slice(0, MAX_TABS)) expect((await h[IPC.appsOpen]({}, id, user)).ok).toBe(true)
    expect((await h[IPC.appsOpen]({}, ids[MAX_TABS], user)).error.code).toBe('too_many_tabs')
    expect(opened).toHaveLength(MAX_TABS)
  })
})
