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
  it('lists valid apps by name and ignores bad manifests, missing entries and duplicate ids', () => {
    install('rita', { id: 'APP003', name: 'Rita', version: '1.0.0' })
    install('mula', { id: 'APP008', name: 'Mula', entry: 'main.html' }, { 'main.html': '<html/>' })
    install('nomanifest', null)
    install('badjson', '{nope')
    install('badid', { id: '../evil', name: 'Evil' })
    install('noentry', { id: 'APP009', name: 'Gone', entry: 'missing.html' })
    install('zdupe', { id: 'APP003', name: 'Rita Copy' })
    expect(discoverApps(root).map((a) => `${a.id}:${a.name}`)).toEqual(['APP008:Mula', 'APP003:Rita'])
    expect(discoverApps(join(root, 'absent'))).toEqual([])
  })
})

describe('resolveAsset', () => {
  it('serves files inside the app folder only', () => {
    const dir = install('safe', { id: 'APP010', name: 'Safe' }, { 'index.html': 'x', 'a.js': 'y' })
    writeFileSync(join(root, 'secret.txt'), 'no')
    expect(resolveAsset({ dir }, '/a.js')).toBe(join(dir, 'a.js'))
    for (const bad of ['/../secret.txt', '/%2e%2e/secret.txt', '/..%2fsecret.txt', '/missing.js', '/%E0%A4%A']) expect(resolveAsset({ dir }, bad)).toBeNull()
  })
})

describe('registerAppHost', () => {
  const setup = (apps: { id: string }[]) => {
    const dir = mkdtempSync(join(tmpdir(), 'chakra-host-'))
    const cli = writeCli(dir, 'cli', `if(q.action==='app.list')return ok({apps:${JSON.stringify(apps)}});ok({})`)
    const appsDir = join(root, 'host-apps-' + Math.random().toString(36).slice(2))
    mkdirSync(appsDir)
    const extra = Array.from({ length: MAX_TABS + 1 }, (_, i) => [`APPX${i}`, `Extra${i}`])
    for (const [id, name] of [['APP003', 'Rita'], ['APP008', 'Mula'], ['APP011', 'Arpana'], ...extra]) {
      mkdirSync(join(appsDir, id)); writeFileSync(join(appsDir, id, 'index.html'), '<html/>')
      writeFileSync(join(appsDir, id, 'chakra-app.json'), JSON.stringify({ id, name }))
    }
    const h: Record<string, (e: unknown, ...a: any[]) => any> = {}
    const opened: string[] = []
    const removed: number[] = []
    const shown: (number | null)[] = []
    const published: TabsState[] = []
    let next = 42
    const host = registerAppHost({
      ipc: { handle: (c, f) => { h[c] = f } }, appsDir, hostAppId: 'APP001', cliPath: async () => cli,
      views: { add: (app) => { opened.push(app.id); return next++ }, show: (id) => { shown.push(id) }, remove: (id) => { removed.push(id) }, publish: (s) => { published.push(s) } }
    })
    return { h, host, opened, removed, shown, published }
  }
  const user = { id: 'EMP1', email: 'a@b.c', name: 'A', role: null }

  it('lists only apps that are both granted in the sheet and installed', async () => {
    const { h } = setup([{ id: 'APP003' }, { id: 'APP099' }]) // APP099 granted but not installed; APP008/APP011 installed but not granted
    expect((await h[IPC.appsList]({}, 'EMP1')).data).toEqual([{ id: 'APP003', name: 'Rita', version: '' }])
    expect((await h[IPC.appsList]({}, 5)).error.code).toBe('invalid_request')
  })
  it('opens a granted app, re-checks access in main, and records the session', async () => {
    const { h, host, opened } = setup([{ id: 'APP003' }])
    expect((await h[IPC.appsOpen]({}, 'APP008', user)).error.code).toBe('app_access_denied')
    expect((await h[IPC.appsOpen]({}, 'APP003', user)).data).toEqual({ opened: true })
    expect(opened).toEqual(['APP003'])
    expect(host.appIdFor({ id: 42 })).toBe('APP003')
    expect(host.sessionFor({ id: 42 }).user).toEqual(user)
    expect(host.appIdFor({ id: 7 })).toBe('APP001') // the host's own window
    expect(await h[IPC.session]({ sender: { id: 42 } })).toMatchObject({ appId: 'APP003' })
  })

  const grants = [{ id: 'APP003' }, { id: 'APP008' }, { id: 'APP011' }]
  it('shows an already open app instead of opening it twice', async () => {
    const { h, opened, shown } = setup(grants)
    await h[IPC.appsOpen]({}, 'APP003', user)
    await h[IPC.appsOpen]({}, 'APP008', user)
    await h[IPC.appsOpen]({}, 'APP003', user)
    expect(opened).toEqual(['APP003', 'APP008'])
    expect((await h[IPC.tabsState]({})).active).toBe('APP003')
    expect(shown.at(-1)).toBe(42)
  })
  it('closing a tab destroys its view, forgets its session and moves to the tab on its left, then the launcher', async () => {
    const { h, host, removed, published } = setup(grants)
    for (const id of ['APP003', 'APP008', 'APP011']) await h[IPC.appsOpen]({}, id, user)
    expect((await h[IPC.tabsClose]({}, 'APP011')).data).toEqual({ tabs: [{ id: 'APP003', name: 'Rita' }, { id: 'APP008', name: 'Mula' }], active: 'APP008' })
    expect(removed).toEqual([44])
    expect(host.appIdFor({ id: 44 })).toBe('APP001')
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
    const { h, opened } = setup(ids.map((id) => ({ id })))
    for (const id of ids.slice(0, MAX_TABS)) expect((await h[IPC.appsOpen]({}, id, user)).ok).toBe(true)
    expect((await h[IPC.appsOpen]({}, ids[MAX_TABS], user)).error.code).toBe('too_many_tabs')
    expect(opened).toHaveLength(MAX_TABS)
  })
})
