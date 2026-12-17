import { existsSync, mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterAll, describe, expect, it } from 'vitest'
import { IPC, MAX_TABS } from '../shared/contract'
import type { TabsState } from '../shared/contract'
import { discoverApps, readManifest, registerAppHost, resolveAsset } from './appHost'
import type { AppConn } from './appHost'
import type { RegistryClient } from './registry'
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
  const setup = (apps: { id: string; name: string }[], suite?: string[]) => {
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
    if (suite) {
      mkdirSync(join(appsDir, 'riddhi')); writeFileSync(join(appsDir, 'riddhi', 'index.html'), '<html/>')
      writeFileSync(join(appsDir, 'riddhi', 'chakra-app.json'), JSON.stringify({ name: 'Riddhi', suite, dataSource: 'virtual' }))
    }
    const went: string[] = []
    const h: Record<string, (e: unknown, ...a: any[]) => any> = {}
    const opened: string[] = []
    const removed: number[] = []
    const shown: (number | null)[] = []
    const published: TabsState[] = []
    let next = 42
    const host = registerAppHost({
      ipc: { handle: (c, f) => { h[c] = f } }, appsDir, hostAppName: 'Chakra', cliPath: async () => cli,
      views: { add: (app) => { opened.push(app.name); return next++ }, show: (id) => { shown.push(id) }, remove: (id) => { removed.push(id) }, go: (id, app) => { went.push(`${id}:${app.name}`) }, publish: (s) => { published.push(s) } }
    })
    return { h, host, opened, removed, shown, published, went }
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
  it('a suite shows its apps inside its own tab: they are not in the launcher, open without a new tab, and Home comes back', async () => {
    const { h, host, opened, went } = setup([{ id: 'APP020', name: 'Riddhi' }, ...grants], ['rita', 'mula'])
    expect((await h[IPC.appsList]({}, 'EMP1')).data.map((a: { name: string }) => a.name)).toEqual(['Riddhi', 'Arpana'])
    await h[IPC.appsOpen]({}, 'APP020', user)
    const wc = { sender: { id: 42 } }
    expect((await h[IPC.suiteMembers](wc)).data.map((a: { name: string }) => a.name)).toEqual(['Rita', 'Mula'])
    expect((await h[IPC.suiteOpen](wc, 'APP011')).error.code).toBe('app_access_denied') // Arpana is not one of Riddhi's apps
    expect((await h[IPC.suiteOpen](wc, 'APP003')).data).toEqual({ opened: true })
    expect(opened).toEqual(['Riddhi']) // no new tab or view
    expect(went).toEqual(['42:Rita'])
    expect(host.appIdFor({ id: 42 })).toBe('APP003')
    expect(host.dataSourceFor({ id: 42 })).toBe('virtual') // Rita inside Riddhi reads the virtual workforce
    expect(host.dataSourceFor({ id: 7 })).toBeUndefined() // the host window, and any app outside a suite, the company
    expect((await h[IPC.tabsState]({})).tabs).toEqual([{ id: 'APP020', name: 'Riddhi', inside: 'Rita' }])
    expect((await h[IPC.tabsHome]({}, 'APP020')).data.tabs).toEqual([{ id: 'APP020', name: 'Riddhi' }])
    expect(went).toEqual(['42:Rita', '42:Riddhi'])
    expect(host.appIdFor({ id: 42 })).toBe('APP020')
    expect((await h[IPC.suiteMembers]({ sender: { id: 7 } })).error.code).toBe('forbidden') // not a suite page
    expect((await h[IPC.tabsHome]({ sender: { id: 42 } }, 'APP020')).error.code).toBe('forbidden') // Home is the shell's button
  })
  it('reads dataSource from a manifest and refuses an unknown one', () => {
    const ok = install('riddhi2', { name: 'Riddhi2', suite: [], dataSource: 'virtual' })
    const bad = install('riddhi3', { name: 'Riddhi3', suite: [], dataSource: 'elsewhere' })
    expect(readManifest(ok)?.dataSource).toBe('virtual')
    expect(readManifest(bad)).toBeNull()
  })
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

describe('apps with their own CLI', () => {
  it('reads cli from the manifest and refuses an app whose cli is unusable', () => {
    install('has-cli', { name: 'HasCli', cli: { path: 'app-cli', args: ['--persistent'] } }, { 'index.html': 'x', 'app-cli': 'x' })
    install('plain-app', { name: 'PlainApp' })
    install('escape-cli', { name: 'EscapeCli', cli: { path: '../secret.txt' } })
    install('missing-cli', { name: 'MissingCli', cli: { path: 'nope' } })
    install('bad-args', { name: 'BadArgs', cli: { path: 'index.html', args: [1] } })
    install('bad-shape', { name: 'BadShape', cli: 'run' })
    const apps = discoverApps(root)
    expect(apps.find((a) => a.name === 'HasCli')?.cli).toEqual({ command: join(root, 'has-cli', 'app-cli'), args: ['--persistent'] })
    expect(apps.find((a) => a.name === 'PlainApp')?.cli).toBeUndefined()
    for (const n of ['EscapeCli', 'MissingCli', 'BadArgs', 'BadShape']) expect(apps.find((a) => a.name === n)).toBeUndefined()
  })

  const setup = (registry?: RegistryClient) => {
    const dir = mkdtempSync(join(tmpdir(), 'chakra-appcli-'))
    const cli = writeCli(dir, 'cli', `if(q.action==='app.list')return ok({apps:[{id:'APP20',name:'Vani'},{id:'APP21',name:'Plain'}]});ok({})`)
    const appsDir = join(dir, 'apps'); const dataRoot = join(dir, 'data')
    for (const [n, cliField] of [['Vani', { path: 'index.html', args: ['--persistent'] }], ['Plain', undefined]] as const) {
      mkdirSync(join(appsDir, n.toLowerCase()), { recursive: true }); writeFileSync(join(appsDir, n.toLowerCase(), 'index.html'), '<html/>')
      writeFileSync(join(appsDir, n.toLowerCase(), 'chakra-app.json'), JSON.stringify({ name: n, ...(cliField ? { cli: cliField } : {}) }))
    }
    const h: Record<string, (e: unknown, ...a: any[]) => any> = {}
    const started: { name: string; env: Record<string, string> }[] = []
    const calls: unknown[][] = []
    const closed: string[] = []
    let next = 70
    registerAppHost({
      ipc: { handle: (c, f) => { h[c] = f } }, appsDir, hostAppName: 'Chakra', cliPath: async () => cli, dataRoot, registry,
      views: { add: () => next++, show: () => undefined, remove: () => undefined, publish: () => undefined },
      connect: (app, env): AppConn => { started.push({ name: app.name, env }); return { invoke: async () => ({ ok: true, data: null }), call: async (...a) => { calls.push(a); return { ok: true, data: { echoed: a[2] } } }, close: async () => { closed.push(app.name) } } }
    })
    return { h, started, calls, closed, dataRoot, appsDir }
  }
  const user = { id: 'EMP9', email: 'a@b.c', name: 'A', role: null }

  it('keeps an app in its suite folder, wherever it is opened from', async () => {
    const { h, started, dataRoot, appsDir } = setup()
    writeFileSync(join(appsDir, 'vani', 'chakra-app.json'), JSON.stringify({ name: 'Vani', cli: { path: 'index.html' }, group: 'karma' }))
    await h[IPC.appsOpen]({}, 'APP20', user)
    expect(started[0].env.CHAKRA_COMMON_DATA).toBe(join(dataRoot, 'common', 'karma'))
    expect(started[0].env.CHAKRA_APP_DATA).toBe(join(dataRoot, 'common', 'karma', 'vani'))
  })
  it('starts the app CLI for the tab with the actor and the one shared data folder set by the host, and creates it', async () => {
    const { h, started, dataRoot } = setup()
    await h[IPC.appsOpen]({}, 'APP20', user)
    expect(started).toEqual([{ name: 'Vani', env: { CHAKRA_ACTOR: 'EMP9', CHAKRA_APP: 'APP20', CHAKRA_APP_NAME: 'Vani', CHAKRA_APP_VERSION: '', CHAKRA_APP_DATA: join(dataRoot, 'common', 'vani'), CHAKRA_COMMON_DATA: join(dataRoot, 'common'), CHAKRA_DATA_ROOT: join(dataRoot, 'common'), VANI_STUDIO_HOME: join(dataRoot, 'common') } }])
    expect(existsSync(join(dataRoot, 'common'))).toBe(true)
    await h[IPC.appsOpen]({}, 'APP21', user)
    expect(started).toHaveLength(1) // an app with no cli starts nothing
  })
  /** A registry in memory: the CLI chosen per app and the data folder, as the CLI's database would answer. */
  const fakeRegistry = (chosen: Record<string, string>, path: string) => {
    const seen: unknown[] = []
    const reg = {
      apps: async () => ({ ok: true, data: [] }),
      register: async (apps: { slug: string }[]) => { seen.push(apps.map((a) => a.slug)); return { ok: true, data: apps.map((a) => ({ slug: a.slug, cliPath: chosen[a.slug] ?? '' })) } },
      setCli: async () => ({ ok: true, data: [] }),
      dataGet: async () => ({ ok: true, data: { path, empty: true } }),
      dataSet: async (p: string) => { path = p; return { ok: true, data: { path, empty: true } } },
      external: { list: async () => [], save: async () => ({ ok: true, data: [] }), remove: async () => ({ ok: true, data: [] }) }
    }
    return { reg: reg as unknown as RegistryClient, seen }
  }
  it('gives every app the registry’s data folder and the CLI chosen for that app only', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'chakra-reg-'))
    const mine = join(dir, 'mine.cmd'); writeFileSync(mine, '')
    const { reg, seen } = fakeRegistry({ vani: mine }, join(dir, 'shared'))
    const { h, started } = setup(reg)
    await h[IPC.appsOpen]({}, 'APP20', user)
    expect(seen).toEqual([['plain', 'vani']])
    expect(started[0].env.CHAKRA_COMMON_DATA).toBe(join(dir, 'shared'))
    expect(started[0].env.CHAKRA_APP_DATA).toBe(join(dir, 'shared', 'vani'))
    expect(existsSync(join(dir, 'shared'))).toBe(true)
  })
  it('does not open an app whose chosen CLI is gone, and says which path', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'chakra-reg-'))
    const { reg } = fakeRegistry({ vani: join(dir, 'gone.cmd') }, join(dir, 'shared'))
    const { h, started } = setup(reg)
    expect(await h[IPC.appsOpen]({}, 'APP20', user)).toMatchObject({ ok: false, error: { code: 'cli_missing' } })
    expect(started).toEqual([])
  })
  it('starts the data folder at the default and records it when the registry has none yet', async () => {
    const { reg } = fakeRegistry({}, '')
    const spy: string[] = []
    const set = reg.dataSet.bind(reg); reg.dataSet = async (p: string) => { spy.push(p); return set(p) }
    const { h, started, dataRoot } = setup(reg)
    await h[IPC.appsOpen]({}, 'APP20', user)
    expect(started[0].env.CHAKRA_COMMON_DATA).toBe(join(dataRoot, 'common'))
    expect(spy).toEqual([join(dataRoot, 'common')])
  })
  it('lets only that app call its own CLI, with checked names and an object payload', async () => {
    const { h, calls } = setup()
    await h[IPC.appsOpen]({}, 'APP20', user) // view 70
    await h[IPC.appsOpen]({}, 'APP21', user) // view 71
    const call = (id: number, r: unknown) => h[IPC.appCall]({ sender: { id } }, r)
    expect(await call(70, { group: 'story', command: 'list', payload: { actorId: 'EMP1' } })).toEqual({ ok: true, data: { echoed: { actorId: 'EMP1' } } })
    expect(calls).toEqual([['story', 'list', { actorId: 'EMP1' }]])
    expect((await call(71, { group: 'story', command: 'list' })).error.code).toBe('no_app_cli')
    expect((await call(7, { group: 'story', command: 'list' })).error.code).toBe('no_app_cli') // the Chakra window itself
    for (const bad of [{ group: '../x', command: 'a' }, { group: 'a', command: 'b c' }, { group: 1, command: 'a' }, { group: 'a', command: 'b', payload: [] }, null])
      expect((await call(70, bad)).error.code).toBe('invalid_request')
    expect(calls).toHaveLength(1)
  })
  it('ends the CLI session with the tab, on close and on close all', async () => {
    const { h, closed } = setup()
    await h[IPC.appsOpen]({}, 'APP20', user)
    await h[IPC.tabsClose]({}, 'APP20')
    expect(closed).toEqual(['Vani'])
    await h[IPC.appsOpen]({}, 'APP20', user)
    await h[IPC.tabsCloseAll]({})
    expect(closed).toEqual(['Vani', 'Vani'])
    expect((await h[IPC.appCall]({ sender: { id: 71 } }, { group: 'a', command: 'b' })).error.code).toBe('no_app_cli')
  })
})

describe('apps with their own main module', () => {
  it('reads main from the manifest (default export name invoke) and refuses an unusable one', () => {
    install('has-main', { name: 'HasMain', main: { path: 'm.cjs' } }, { 'index.html': 'x', 'm.cjs': 'x' })
    install('named-main', { name: 'NamedMain', main: { path: 'm.cjs', export: 'invokeChannel' } }, { 'index.html': 'x', 'm.cjs': 'x' })
    install('electron-main', { name: 'ElectronMain', main: { path: 'm.cjs', electron: true } }, { 'index.html': 'x', 'm.cjs': 'x' })
    install('escape-main', { name: 'EscapeMain', main: { path: '../secret.txt' } })
    install('bad-export', { name: 'BadExport', main: { path: 'index.html', export: 'a b;c' } })
    const apps = discoverApps(root)
    expect(apps.find((a) => a.name === 'HasMain')?.main).toEqual({ module: join(root, 'has-main', 'm.cjs'), exportName: 'invoke', electron: false })
    expect(apps.find((a) => a.name === 'NamedMain')?.main?.exportName).toBe('invokeChannel')
    expect([apps.find((a) => a.name === 'HasMain')?.main?.electron, apps.find((a) => a.name === 'ElectronMain')?.main?.electron]).toEqual([false, true])
    for (const n of ['EscapeMain', 'BadExport']) expect(apps.find((a) => a.name === n)).toBeUndefined()
  })

  it('runs the real module for the tab, answers only that tab and ends with it', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'chakra-hostmain-'))
    const cli = writeCli(dir, 'cli', `if(q.action==='app.list')return ok({apps:[{id:'APP30',name:'Voice'},{id:'APP31',name:'Plain'}]});ok({})`)
    const appsDir = join(dir, 'apps')
    for (const n of ['voice', 'plain']) { mkdirSync(join(appsDir, n), { recursive: true }); writeFileSync(join(appsDir, n, 'index.html'), '<html/>') }
    writeFileSync(join(appsDir, 'voice', 'm.cjs'), "exports.invoke = async (c, ...a) => ({ c, a, actor: process.env.CHAKRA_ACTOR, data: process.env.CHAKRA_APP_DATA, pid: process.pid })")
    writeFileSync(join(appsDir, 'voice', 'chakra-app.json'), JSON.stringify({ name: 'Voice', main: { path: 'm.cjs' } }))
    writeFileSync(join(appsDir, 'plain', 'chakra-app.json'), JSON.stringify({ name: 'Plain' }))
    const h: Record<string, (e: unknown, ...a: any[]) => any> = {}
    let next = 90
    registerAppHost({
      ipc: { handle: (c, f) => { h[c] = f } }, appsDir, hostAppName: 'Chakra', cliPath: async () => cli, dataRoot: join(dir, 'data'),
      views: { add: () => next++, show: () => undefined, remove: () => undefined, publish: () => undefined }
    })
    const u = { id: 'EMP9', email: 'a@b.c', name: 'A', role: null }
    await h[IPC.appsOpen]({}, 'APP30', u) // view 90
    await h[IPC.appsOpen]({}, 'APP31', u) // view 91
    expect((await h[IPC.appInvoke]({ sender: { id: 90 } }, { channel: 'app:version' })).ok).toBe(true) // colon names are fine
    const r = await h[IPC.appInvoke]({ sender: { id: 90 } }, { channel: 'list-projects', args: ['p1'] })
    expect(r).toMatchObject({ ok: true, data: { c: 'list-projects', a: ['p1'], actor: 'EMP9', data: join(dir, 'data', 'common', 'voice') } })
    expect((await h[IPC.appInvoke]({ sender: { id: 91 } }, { channel: 'x' })).error.code).toBe('no_app_main')
    expect((await h[IPC.appInvoke]({ sender: { id: 7 } }, { channel: 'x' })).error.code).toBe('no_app_main')
    for (const bad of [{ channel: '../x' }, { channel: 'a..b' }, { channel: 'a b' }, { channel: 5 }, { channel: 'a', args: 'z' }, null]) expect((await h[IPC.appInvoke]({ sender: { id: 90 } }, bad)).error.code).toBe('invalid_request')
    const pid = r.data.pid as number
    await h[IPC.tabsClose]({}, 'APP30')
    await new Promise((res) => setTimeout(res, 600))
    expect(() => process.kill(pid, 0)).toThrow() // the module's process ended with the tab
  })
})

describe('events and dialogs of a main module', () => {
  it('delivers a module event to its own tab only and runs its dialog request on the host', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'chakra-hostev-'))
    const cli = writeCli(dir, 'cli', `if(q.action==='app.list')return ok({apps:[{id:'APP40',name:'Evt'}]});ok({})`)
    const appsDir = join(dir, 'apps'); mkdirSync(join(appsDir, 'evt'), { recursive: true })
    writeFileSync(join(appsDir, 'evt', 'index.html'), '<html/>')
    writeFileSync(join(appsDir, 'evt', 'm.cjs'), "const { ipcMain, dialog } = require('electron'); let emit; exports.init = async (h) => { emit = h.emit }; ipcMain.handle('go', async () => { emit('run:event', { ok: 1 }); return dialog.showOpenDialog({ title: 'T' }); });")
    writeFileSync(join(appsDir, 'evt', 'chakra-app.json'), JSON.stringify({ name: 'Evt', main: { path: 'm.cjs', electron: true } }))
    const h: Record<string, (e: unknown, ...a: any[]) => any> = {}
    const sent: unknown[][] = []
    const dialogs: unknown[][] = []
    registerAppHost({
      ipc: { handle: (c, f) => { h[c] = f } }, appsDir, hostAppName: 'Chakra', cliPath: async () => cli, dataRoot: join(dir, 'data'),
      views: { add: () => 120, show: () => undefined, remove: () => undefined, publish: () => undefined, send: (id, c, d) => { sent.push([id, c, d]) } },
      dialog: async (k, p) => { dialogs.push([k, p]); return { canceled: true, filePaths: [] } }
    })
    await h[IPC.appsOpen]({}, 'APP40', { id: 'EMP9', email: 'a@b.c', name: 'A', role: null })
    const r = await h[IPC.appInvoke]({ sender: { id: 120 } }, { channel: 'go', args: [] })
    expect(r).toEqual({ ok: true, data: { canceled: true, filePaths: [] } })
    expect(sent).toEqual([[120, 'run:event', { ok: 1 }]])
    expect(dialogs).toEqual([['dialog.open', { title: 'T' }]])
    await h[IPC.tabsClose]({}, 'APP40')
  })
})
