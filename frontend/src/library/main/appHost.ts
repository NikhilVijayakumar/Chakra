import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { join, resolve, sep } from 'node:path'
import { pathToFileURL } from 'node:url'
import { IPC, MAX_TABS, TAB_BAR_HEIGHT } from '../shared/contract'
import type { AppSession, Envelope, LaunchableApp, TabsState, User } from '../shared/contract'
import { runCli } from './cliClient'
import type { IpcLike } from './register'

/** Every installed app is a folder with this file next to its built renderer. */
export const MANIFEST = 'chakra-app.json'
export const SCHEME = 'chakra-app'
const ID = /^[A-Za-z0-9_-]{1,64}$/

export interface InstalledApp {
  /** The app's id in the sheet's App tab (for example `APP003`). */
  id: string
  name: string
  version: string
  /** HTML entry, relative to `dir`. */
  entry: string
  dir: string
}

const fail = (code: string, message: string): Envelope<never> => ({ ok: false, error: { code, message } })

/** The app's static root: `entry` must be a relative path that stays inside `dir` and exists. */
export const resolveAsset = (app: Pick<InstalledApp, 'dir'>, pathname: string): string | null => {
  let rel: string
  try { rel = decodeURIComponent(pathname) } catch { return null }
  const root = resolve(app.dir)
  const full = resolve(root, '.' + (rel.startsWith('/') ? rel : '/' + rel))
  if (full !== root && !full.startsWith(root + sep)) return null
  try { return statSync(full).isFile() ? full : null } catch { return null }
}

export const readManifest = (dir: string): InstalledApp | null => {
  try {
    const m = JSON.parse(readFileSync(join(dir, MANIFEST), 'utf8')) as Record<string, unknown>
    if (typeof m.id !== 'string' || !ID.test(m.id) || typeof m.name !== 'string' || !m.name.trim()) return null
    const entry = typeof m.entry === 'string' ? m.entry : 'index.html'
    const app: InstalledApp = { id: m.id, name: m.name, version: typeof m.version === 'string' ? m.version : '', entry, dir }
    return resolveAsset(app, '/' + entry) ? app : null
  } catch {
    return null
  }
}

/** Installed apps under `appsDir`, by name. A folder without a valid manifest is ignored; the first of a duplicate id wins. */
export const discoverApps = (appsDir: string): InstalledApp[] => {
  if (!existsSync(appsDir)) return []
  const seen = new Set<string>()
  const apps: InstalledApp[] = []
  for (const d of readdirSync(appsDir).sort()) {
    const dir = join(appsDir, d)
    try { if (!statSync(dir).isDirectory()) continue } catch { continue }
    const app = readManifest(dir)
    if (app && !seen.has(app.id)) { seen.add(app.id); apps.push(app) }
  }
  return apps.sort((a, b) => a.name.localeCompare(b.name))
}

/** The windowing side of the tabs, so the tab logic is testable without Electron. Ids are webContents ids. */
export interface TabViews {
  /** Create the app's view (hidden) and load it. */
  add: (app: InstalledApp) => number
  /** Show one view and hide the others; null hides them all (the launcher is showing). */
  show: (id: number | null) => void
  /** Destroy a view and free its web contents. */
  remove: (id: number) => void
  /** Tell the shell renderer the tab state changed. */
  publish: (state: TabsState) => void
}

export interface AppHostOptions {
  ipc: IpcLike
  appsDir: string
  /** The host's own id in the sheet (it must be an enabled App). */
  hostAppId: string
  cliPath: () => Promise<string | null>
  /** Tab views. Defaults to Electron `WebContentsView`s inside the window returned by `window`. */
  views?: TabViews
  /** The Chakra window (Electron `BrowserWindow`); needed by the default views. */
  window?: () => unknown
}

export interface AppHost {
  /** App id for a renderer that sent an IPC call: an embedded app's own id, or the host's id. */
  appIdFor: (sender: unknown) => string
  sessionFor: (sender: unknown) => AppSession
  /** True for an embedded app's window; false for the Chakra window itself. */
  isApp: (sender: unknown) => boolean
}

/** Call before `app.whenReady()`: the scheme must be privileged before Electron is ready. */
export const prepareAppHost = (): void => {
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  const { protocol } = require('electron')
  protocol.registerSchemesAsPrivileged([{ scheme: SCHEME, privileges: { standard: true, secure: true, supportFetchAPI: true } }])
}

/** One `WebContentsView` per app tab inside the Chakra window, below the shell's tab strip. */
const electronViews = (appsDir: string, preload: string, getWindow: () => unknown): TabViews => {
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  const { WebContentsView, net, protocol, shell } = require('electron')
  type View = { webContents: { id: number; close(): void; loadURL(u: string): Promise<void>; on: (e: string, f: (...a: never[]) => void) => void; setWindowOpenHandler: (f: (d: { url: string }) => { action: string }) => void }; setBounds(b: object): void; setVisible(v: boolean): void }
  const views = new Map<number, View>()
  let ready = false
  const win = () => getWindow() as { contentView: { addChildView(v: View): void; removeChildView(v: View): void }; getContentSize(): number[]; on(e: string, f: () => void): void; webContents: { send(c: string, s: TabsState): void } }
  const layout = (v: View): void => {
    const [width, height] = win().getContentSize()
    v.setBounds({ x: 0, y: TAB_BAR_HEIGHT, width, height: Math.max(0, height - TAB_BAR_HEIGHT) })
  }
  const init = (): void => {
    ready = true
    protocol.handle(SCHEME, (req: Request) => {
      const url = new URL(req.url)
      const owner = discoverApps(appsDir).find((a) => a.id.toLowerCase() === url.hostname.toLowerCase())
      const file = owner && resolveAsset(owner, url.pathname === '/' ? '/' + owner.entry : url.pathname)
      return file ? net.fetch(pathToFileURL(file).toString()) : new Response('Not found', { status: 404 })
    })
    win().on('resize', () => views.forEach(layout))
  }
  return {
    add: (app) => {
      if (!ready) init()
      const view: View = new WebContentsView({ webPreferences: { preload, contextIsolation: true, sandbox: true, nodeIntegration: false, webviewTag: false } })
      const origin = `${SCHEME}://${app.id.toLowerCase()}/`
      view.webContents.on('will-navigate', (e: { preventDefault(): void }, to: string) => { if (!to.startsWith(origin)) e.preventDefault() })
      view.webContents.setWindowOpenHandler(({ url }) => {
        if (/^https:\/\//.test(url)) void shell.openExternal(url)
        return { action: 'deny' }
      })
      view.setVisible(false)
      win().contentView.addChildView(view)
      layout(view)
      void view.webContents.loadURL(origin + app.entry)
      views.set(view.webContents.id, view)
      return view.webContents.id
    },
    show: (id) => views.forEach((v, k) => v.setVisible(k === id)),
    remove: (id) => {
      const v = views.get(id)
      if (!v) return
      views.delete(id)
      win().contentView.removeChildView(v)
      v.webContents.close() // frees the renderer process and its memory
    },
    publish: (state) => win().webContents.send(IPC.tabsChanged, state)
  }
}

/**
 * The launcher side of Chakra: which installed apps this user may open, and the tabs they run in (one view per
 * open app, each with the Chakra bridge). Access is decided by the CLI from the sheet; main re-checks it on open and
 * never trusts the renderer. Only the shell's own renderer may open, switch or close tabs: an app's calls are refused.
 */
export const registerAppHost = (opts: AppHostOptions & { preload?: string }): AppHost => {
  const sessions = new Map<number, AppSession>() // webContents id -> app session (empty for the shell itself)
  const views = opts.views ?? electronViews(opts.appsDir, opts.preload ?? '', opts.window ?? (() => null))
  const tabs: { id: string; name: string; wc: number }[] = []
  let active: string | null = null
  const state = (): TabsState => ({ tabs: tabs.map(({ id, name }) => ({ id, name })), active })
  const change = (): TabsState => {
    views.show(tabs.find((t) => t.id === active)?.wc ?? null)
    views.publish(state())
    return state()
  }
  const fromApp = (e: unknown): boolean => sessions.has((e as { sender?: { id?: number } })?.sender?.id ?? -1)
  const shellOnly = (e: unknown): Envelope<never> | null => (fromApp(e) ? fail('forbidden', 'Only the Chakra window can do this.') : null)
  const close = (id: string): void => {
    const i = tabs.findIndex((t) => t.id === id)
    if (i < 0) return
    const [t] = tabs.splice(i, 1)
    sessions.delete(t.wc)
    views.remove(t.wc)
    if (active === id) active = tabs[Math.max(0, i - 1)]?.id ?? null
  }

  const launchable = async (userId: string): Promise<Envelope<{ granted: LaunchableApp[]; installed: InstalledApp[] }>> => {
    const cli = await opts.cliPath()
    if (!cli) return fail('cli_unavailable', 'CLI location is not configured')
    const r = await runCli(cli, 'app', 'list', { appId: opts.hostAppId, employeeId: userId })
    if (!r.ok) return r
    const installed = discoverApps(opts.appsDir)
    const names = new Map(installed.map((a) => [a.id, a]))
    const granted = ((r.data as { apps?: { id: string }[] }).apps ?? [])
      .filter((a) => names.has(a.id))
      .map((a) => ({ id: a.id, name: names.get(a.id)!.name, version: names.get(a.id)!.version }))
    return { ok: true, data: { granted, installed } }
  }

  opts.ipc.handle(IPC.appsList, async (e, userId: unknown) => {
    const denied = shellOnly(e)
    if (denied) return denied
    if (typeof userId !== 'string' || !userId) return fail('invalid_request', 'userId must be a string')
    const r = await launchable(userId)
    return r.ok ? { ok: true, data: r.data.granted } : r
  })
  opts.ipc.handle(IPC.appsOpen, async (e, appId: unknown, user: unknown) => {
    const denied = shellOnly(e)
    if (denied) return denied
    const u = user as User | null
    if (typeof appId !== 'string' || !u || typeof u.id !== 'string') return fail('invalid_request', 'appId and user are required')
    const r = await launchable(u.id)
    if (!r.ok) return r
    const app = r.data.installed.find((a) => a.id === appId)
    if (!app || !r.data.granted.some((g) => g.id === appId)) return fail('app_access_denied', 'You do not have access to this app.')
    if (!tabs.some((t) => t.id === appId)) {
      if (tabs.length >= MAX_TABS) return fail('too_many_tabs', `Close a tab first: at most ${MAX_TABS} apps can be open.`)
      const wc = views.add(app)
      sessions.set(wc, { appId: app.id, user: u })
      tabs.push({ id: app.id, name: app.name, wc })
    }
    active = appId
    change()
    return { ok: true, data: { opened: true } }
  })
  opts.ipc.handle(IPC.tabsState, (e) => shellOnly(e) ?? state())
  opts.ipc.handle(IPC.tabsActivate, (e, id: unknown) => {
    const denied = shellOnly(e)
    if (denied) return denied
    if (id !== null && !tabs.some((t) => t.id === id)) return fail('not_found', 'That tab is not open.')
    active = id as string | null
    return { ok: true, data: change() }
  })
  opts.ipc.handle(IPC.tabsClose, (e, id: unknown) => {
    const denied = shellOnly(e)
    if (denied) return denied
    if (typeof id !== 'string') return fail('invalid_request', 'id must be a string')
    close(id)
    return { ok: true, data: change() }
  })
  opts.ipc.handle(IPC.tabsCloseAll, (e) => {
    const denied = shellOnly(e)
    if (denied) return denied
    for (const t of [...tabs]) close(t.id)
    active = null
    return { ok: true, data: change() }
  })
  const sessionFor = (sender: unknown): AppSession => sessions.get((sender as { id?: number })?.id ?? -1) ?? { appId: opts.hostAppId, user: null }
  opts.ipc.handle(IPC.session, (e) => sessionFor((e as { sender?: unknown })?.sender))
  return { appIdFor: (s) => sessionFor(s).appId, sessionFor, isApp: (s) => sessions.has((s as { id?: number })?.id ?? -1) }
}
