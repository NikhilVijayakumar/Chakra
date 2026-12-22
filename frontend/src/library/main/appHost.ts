import { existsSync, mkdirSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { basename, extname, isAbsolute, join, resolve, sep } from 'node:path'
import { pathToFileURL } from 'node:url'
import { HOSTED_MAIN_FLAG, IPC, MAX_TABS, TAB_BAR_HEIGHT } from '../shared/contract'
import type { AppSession, Envelope, LaunchableApp, TabsState, User } from '../shared/contract'
import { runCli } from './cliClient'
import { AppMain } from './appMain'
import { ChakraConnection } from './connection'
import type { IpcLike } from './register'
import type { RegistryClient } from './registry'

/** Every installed app is a folder with this file next to its built renderer. */
export const MANIFEST = 'chakra-app.json'
export const SCHEME = 'chakra-app'
const ID = /^[A-Za-z0-9_-]{1,64}$/

export interface InstalledApp {
  /** The app's name, which is how it is matched to its row in the sheet's App tab (the id comes from the synced sheet, never the manifest). */
  name: string
  /** The app's folder name: a stable host for its chakra-app:// URL. */
  slug: string
  version: string
  /** About text from `about/about.json` in the app folder (all optional). */
  description: string
  overview: string
  icon: string | null
  /** HTML entry, relative to `dir`. */
  entry: string
  dir: string
  /** The app's own backend (`cli: { path, args }` in the manifest): the file inside `dir` and its arguments. Absent for an app that only uses Chakra's CLI. */
  cli?: { command: string; args: string[] }
  /** The app's own main-process logic (`main: { path, export }`): a module inside `dir` exporting `(channel, ...args) => result`, run by the host in a separate Node process. */
  main?: { module: string; exportName: string; electron: boolean }
  /** A suite is one app (one tab) that shows other apps, by name, one at a time; those apps are not in the launcher on their own. */
  suite?: string[]
  /** The suite whose data folder holds the app's own (`group`, written by the build). */
  group?: string
  /** `virtual` (a suite's `dataSource`): every call from the page of that suite, and of the apps it shows, is marked `dataSource: virtual`, so the CLI answers from the virtual workforce, not the company. */
  dataSource?: 'virtual'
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

const ICON_TYPES: Record<string, string> = { '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp' }

/** `about/about.json` ({description, overview, icon}; the last two name files inside `about/`) read into text and a data URL. */
const readAbout = (dir: string): Pick<InstalledApp, 'description' | 'overview' | 'icon'> => {
  const about = { description: '', overview: '', icon: null as string | null }
  try {
    const meta = JSON.parse(readFileSync(join(dir, 'about', 'about.json'), 'utf8')) as Record<string, unknown>
    const inside = (name: unknown): string | null => (typeof name === 'string' && name ? resolveAsset({ dir: join(dir, 'about') }, '/' + name) : null)
    if (typeof meta.description === 'string') about.description = meta.description.trim()
    const md = inside(meta.overview ?? 'overview.md')
    if (md && statSync(md).size < 512 * 1024) about.overview = readFileSync(md, 'utf8')
    const icon = inside(meta.icon)
    const type = icon && ICON_TYPES[extname(icon).toLowerCase()]
    if (icon && type && statSync(icon).size < 256 * 1024) about.icon = `data:${type};base64,${readFileSync(icon).toString('base64')}`
  } catch { /* an app without about info just has none */ }
  return about
}

export const readManifest = (dir: string): InstalledApp | null => {
  try {
    const m = JSON.parse(readFileSync(join(dir, MANIFEST), 'utf8')) as Record<string, unknown>
    const slug = basename(dir).toLowerCase()
    if (!ID.test(slug) || typeof m.name !== 'string' || !m.name.trim()) return null
    const entry = typeof m.entry === 'string' ? m.entry : 'index.html'
    const app: InstalledApp = { slug, name: m.name.trim(), version: typeof m.version === 'string' ? m.version : '', ...readAbout(dir), entry, dir }
    if (!resolveAsset(app, '/' + entry)) return null
    if (m.cli !== undefined) {  // declared but unusable: the app is not installed, rather than opened without its backend
      const c = m.cli as { path?: unknown; args?: unknown }
      const args = c && Array.isArray(c.args) ? c.args : []
      const command = c && typeof c.path === 'string' ? resolveAsset(app, '/' + c.path) : null
      if (!command || args.length > 20 || !args.every((a) => typeof a === 'string')) return null
      app.cli = { command, args: args as string[] }
    }
    if (m.main !== undefined) {
      const c = m.main as { path?: unknown; export?: unknown; electron?: unknown }
      const exportName = c && c.export !== undefined ? c.export : 'invoke'
      const module = c && typeof c.path === 'string' ? resolveAsset(app, '/' + c.path) : null
      if (!module || typeof exportName !== 'string' || !/^[A-Za-z_$][\w$]{0,40}$/.test(exportName)) return null
      app.main = { module, exportName, electron: c.electron === true }
    }
    if (m.suite !== undefined) {
      if (!Array.isArray(m.suite) || m.suite.length > 20 || !m.suite.every((n) => typeof n === 'string' && n.trim())) return null
      app.suite = (m.suite as string[]).map((n) => n.trim().toLowerCase())
    }
    if (m.group !== undefined) {  // the suite whose data folder holds this app's own
      if (typeof m.group !== 'string' || !ID.test(m.group)) return null
      app.group = m.group
    }
    if (m.dataSource !== undefined) {
      if (m.dataSource !== 'virtual') return null
      app.dataSource = 'virtual'
    }
    return app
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
    if (app && !seen.has(app.name.toLowerCase())) { seen.add(app.name.toLowerCase()); apps.push(app) }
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
  /** Load another installed app into an open view (a suite showing a member, or going back home). */
  go?: (id: number, app: InstalledApp) => void
  /** Send an event from an app's module to that app's page. */
  send?: (id: number, channel: string, data: unknown) => void
}

export interface AppHostOptions {
  ipc: IpcLike
  appsDir: string
  /** The host's own name in the sheet's App tab (it must be an enabled App); its id is resolved from the synced sheet. */
  hostAppName: string
  cliPath: () => Promise<string | null>
  /** Tab views. Defaults to Electron `WebContentsView`s inside the window returned by `window`. */
  views?: TabViews
  /** The Chakra window (Electron `BrowserWindow`); needed by the default views. */
  window?: () => unknown
  /** The default data folder, `<dataRoot>/common`, used until the owner sets one in the registry. Each app gets its own folder inside it (named after the app); the folder itself is the shared one. Required for apps with their own CLI. */
  dataRoot?: string
  /** Chakra's registry (its database, not the cache): which CLI each app runs and the one data folder. Without it the shipped CLI and the default folder are used. */
  registry?: RegistryClient
  /** Test seam: starts an app CLI session (default: a persistent adhara-sutra session of the app's `cli`). `hooks` reach the app's tab. */
  connect?: (app: InstalledApp, env: Record<string, string>, hooks: ConnHooks) => AppConn
  /** A dialog the app's module asked for (default: Electron's, on the Chakra window). Returns what the module's dialog call gets back. */
  dialog?: (kind: string, payload: unknown) => Promise<unknown>
}

/** What the host gives a module's session: a way to the tab's page and to the host's dialogs. */
export interface ConnHooks {
  emit(channel: string, data: unknown): void
  ask(kind: string, payload: unknown): Promise<unknown>
}

/** One app's backend session. It starts on first use and ends with the tab. */
export interface AppConn {
  /** A command on the app's own adhara-sutra CLI (manifest `cli`). */
  call(group: string, command: string, payload: Record<string, unknown>): Promise<Envelope<unknown>>
  /** A channel of the app's own main module (manifest `main`). */
  invoke(channel: string, args: unknown[]): Promise<Envelope<unknown>>
  close(): Promise<void>
}

export interface AppHost {
  /** Sheet app id for a renderer that sent an IPC call: an embedded app's id, or '' for the host window (identified by name). */
  appIdFor: (sender: unknown) => string
  /** Send one event to the page of every open app tab. */
  broadcast: (channel: string, data: unknown) => void
  /** The project open on the page of the active app tab, as that page reported it; null when none or the shell is showing. */
  activeContext: () => { projectId: string; page?: string } | null
  /** Whether desktop notifications are on: the owner's switch, as the app page last reported it (on until a page says otherwise). */
  notifyOn: () => boolean
  /** The data source the page's calls are made against: 'virtual' inside a suite that declares it, else undefined (the company). */
  dataSourceFor: (sender: unknown) => 'virtual' | undefined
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
  const origins = new Map<number, (o: string) => void>() // webContents id -> set the origin its page may navigate within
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
      const owner = discoverApps(appsDir).find((a) => a.slug === url.hostname.toLowerCase())
      const file = owner && resolveAsset(owner, url.pathname === '/' ? '/' + owner.entry : url.pathname)
      return file ? net.fetch(pathToFileURL(file).toString()) : new Response('Not found', { status: 404 })
    })
    win().on('resize', () => views.forEach(layout))
  }
  return {
    add: (app) => {
      if (!ready) init()
      const view: View = new WebContentsView({ webPreferences: { preload, contextIsolation: true, sandbox: true, nodeIntegration: false, webviewTag: false, additionalArguments: app.main ? [HOSTED_MAIN_FLAG] : [] } })
      let origin = `${SCHEME}://${app.slug}/`
      origins.set(view.webContents.id, (o: string) => { origin = o })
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
    go: (id, app) => {
      const o = `${SCHEME}://${app.slug}/`
      origins.get(id)?.(o)
      void views.get(id)?.webContents.loadURL(o + app.entry)
    },
    show: (id) => views.forEach((v, k) => v.setVisible(k === id)),
    remove: (id) => {
      const v = views.get(id)
      if (!v) return
      views.delete(id)
      origins.delete(id)
      win().contentView.removeChildView(v)
      v.webContents.close() // frees the renderer process and its memory
    },
    publish: (state) => win().webContents.send(IPC.tabsChanged, state),
    send: (id, channel, data) => { (views.get(id)?.webContents as unknown as { send(c: string, p: unknown): void } | undefined)?.send(IPC.appEvent, { channel, data }) }
  }
}

/** The page-to-picture work a module may ask for: an HTML file drawn in a hidden window with no script and no network, returned as base64. */
const RENDER_PARTITION = 'chakra-render'
const renderFile = async (kind: string, p: Record<string, unknown>): Promise<string> => {
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  const { BrowserWindow, session } = require('electron')
  const file = p.file
  if (typeof file !== 'string' || !isAbsolute(file) || !/\.html?$/i.test(file) || !existsSync(file)) throw new Error('window needs an existing .html file')
  const int = (v: unknown, lo: number, hi: number): number | undefined => (Number.isInteger(v) && (v as number) >= lo && (v as number) <= hi ? (v as number) : undefined)
  const width = int(p.width, 1, 8000)
  const height = int(p.height, 1, 8000)
  const win = new BrowserWindow({ show: false, ...(width && height ? { width, height, useContentSize: true } : {}), webPreferences: { sandbox: true, javascript: false, webSecurity: true, offscreen: kind === 'window.png', partition: RENDER_PARTITION } })
  try {
    // a session of its own: the filter must never touch the app tabs, which share the default one
    session.fromPartition(RENDER_PARTITION).webRequest.onBeforeRequest((d: { url: string }, cb: (r: { cancel: boolean }) => void) => cb({ cancel: !/^(file|data):/i.test(d.url) }))
    const painted = new Promise<void>((done) => { win.webContents.once('paint', () => done()) })
    await win.loadFile(file)
    if (kind === 'window.pdf') {
      const o = (p.options && typeof p.options === 'object' ? p.options : {}) as Record<string, unknown>
      const data = await win.webContents.printToPDF({ preferCSSPageSize: o.preferCSSPageSize === true, printBackground: o.printBackground === true })
      return Buffer.from(data).toString('base64')
    }
    const r = (p.rect && typeof p.rect === 'object' ? p.rect : {}) as Record<string, unknown>
    const rect = { x: int(r.x, 0, 8000) ?? 0, y: int(r.y, 0, 8000) ?? 0, width: int(r.width, 1, 8000) ?? width ?? 1, height: int(r.height, 1, 8000) ?? height ?? 1 }
    await Promise.race([painted, new Promise<void>((done) => setTimeout(done, 3000))]) // an offscreen window has nothing to capture before its first paint
    return win.webContents.capturePage(rect).then((img: { toPNG(): Buffer }) => img.toPNG().toString('base64'))
  } finally {
    win.destroy()
  }
}

/** What a module may ask the host for: dialogs on the Chakra window and file rendering. Only plain display options pass; the module never gets a window. */
const electronDialog = (getWindow: () => unknown) => async (kind: string, payload: unknown): Promise<unknown> => {
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  const { dialog } = require('electron')
  const p = (payload && typeof payload === 'object' ? payload : {}) as Record<string, unknown>
  if (kind === 'window.pdf' || kind === 'window.png') return renderFile(kind, p)
  const opts: Record<string, unknown> = {}
  for (const k of ['title', 'defaultPath', 'filters', 'properties', 'message', 'detail', 'buttons', 'type', 'defaultId', 'cancelId']) if (k in p) opts[k] = p[k]
  const win = getWindow()
  if (kind === 'dialog.open') return win ? dialog.showOpenDialog(win, opts) : dialog.showOpenDialog(opts)
  if (kind === 'dialog.save') return win ? dialog.showSaveDialog(win, opts) : dialog.showSaveDialog(opts)
  if (kind === 'dialog.message') return win ? dialog.showMessageBox(win, opts) : dialog.showMessageBox(opts)
  throw new Error('unsupported request')
}

/**
 * The launcher side of Chakra: which installed apps this user may open, and the tabs they run in (one view per
 * open app, each with the Chakra bridge). Access is decided by the CLI from the sheet; main re-checks it on open and
 * never trusts the renderer. Only the shell's own renderer may open, switch or close tabs: an app's calls are refused.
 */
export const registerAppHost = (opts: AppHostOptions & { preload?: string }): AppHost => {
  const sessions = new Map<number, AppSession>() // webContents id -> app session (empty for the shell itself)
  const views = opts.views ?? electronViews(opts.appsDir, opts.preload ?? '', opts.window ?? (() => null))
  const conns = new Map<number, AppConn>() // webContents id -> that app's own CLI session
  const connect =
    opts.connect ??
    ((app, env, hooks): AppConn => {
      const cli = app.cli && new ChakraConnection(app.cli.command, { command: app.cli.command, args: app.cli.args, env, plain: true })
      const main = app.main && new AppMain(app.main.module, app.main.exportName, env, { electron: app.main.electron, onEvent: hooks.emit, onAsk: hooks.ask })
      return {
        call: async (g, c, p) => (cli ? cli.call(g, c, p) : fail('no_app_cli', 'This app has no backend of its own.')),
        invoke: async (channel, args) => (main ? main.invoke(channel, args) : fail('no_app_main', 'This app has no main module.')),
        close: async () => { await cli?.close(); await main?.close() }
      }
    })
  const tabs: { id: string; name: string; wc: number; app: InstalledApp; inside?: string; home?: AppConn }[] = []
  let active: string | null = null
  const state = (): TabsState => ({ tabs: tabs.map(({ id, name, inside }) => ({ id, name, ...(inside ? { inside } : {}) })), active })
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
    contexts.delete(t.wc)
    void conns.get(t.wc)?.close()
    void t.home?.close()
    conns.delete(t.wc)
    views.remove(t.wc)
    if (active === id) active = tabs[Math.max(0, i - 1)]?.id ?? null
  }

  let chosen = new Map<string, string>() // slug -> the CLI the owner chose for that app
  const launchable = async (userId: string): Promise<Envelope<{ granted: LaunchableApp[]; installed: InstalledApp[]; memberApps: LaunchableApp[] }>> => {
    const cli = await opts.cliPath()
    if (!cli) return fail('cli_unavailable', 'CLI location is not configured')
    const installed = discoverApps(opts.appsDir)
    // tell the registry what is installed (it keeps each app's chosen CLI); a registry that cannot answer leaves the shipped CLIs
    if (opts.registry) { const reg = await opts.registry.register(installed.map((a) => ({ slug: a.slug, name: a.name, version: a.version, bundledCli: a.cli?.command ?? '' }))); if (reg.ok) chosen = new Map(reg.data.filter((x) => x.cliPath).map((x) => [x.slug, x.cliPath])) }
    // after registering: without sign-in the CLI lists what is installed
    const r = await runCli(cli, 'app', 'list', { appName: opts.hostAppName, employeeId: userId })
    if (!r.ok) return r
    const byName = new Map(installed.map((a) => [a.name.toLowerCase(), a]))
    const members = new Set(installed.flatMap((a) => a.suite ?? [])) // apps a suite shows inside itself are not in the launcher on their own
    const all = ((r.data as { apps?: { id: string; name: string }[] }).apps ?? []).filter((a) => byName.has(a.name.trim().toLowerCase()))
    const granted = all
      .filter((a) => !members.has(a.name.trim().toLowerCase()))
      .map((a) => {
        const i = byName.get(a.name.trim().toLowerCase())!
        return { id: a.id, name: a.name, version: i.version, description: i.description, overview: i.overview, icon: i.icon }
      })
    const memberApps = all.filter((a) => members.has(a.name.trim().toLowerCase())).map((a) => { const i = byName.get(a.name.trim().toLowerCase())!; return { id: a.id, name: a.name, version: i.version, description: i.description, overview: i.overview, icon: i.icon } })
    return { ok: true, data: { granted, installed, memberApps } }
  }

  /** The app's own backend, when it has one: run as `u`, in its own folder inside the data folder. */
  const startConn = async (app: InstalledApp, grant: LaunchableApp, u: User, wcId: () => number): Promise<Envelope<AppConn | undefined>> => {
    if (!app.cli && !app.main) return { ok: true, data: undefined }
    if (!opts.dataRoot) return fail('internal', 'This app needs a data folder and the host has none.')
    // one folder for every app: the registry's, else the default
    const where = opts.registry ? await opts.registry.dataGet() : null
    const data = where?.ok && where.data.path ? where.data.path : join(opts.dataRoot, 'common')
    if (opts.registry && where?.ok && !where.data.path) await opts.registry.dataSet(data)
    const suite = app.group ? join(data, app.group) : data // <data>/<suite>/<app>; the app a suite is named after has the suite's folder
    const own = app.group === app.slug ? suite : join(suite, app.slug)
    mkdirSync(own, { recursive: true })
    const pick = chosen.get(app.slug)
    if (pick && app.cli) {
      if (!existsSync(pick)) return fail('cli_missing', `The CLI chosen for ${app.name} is not at ${pick}. Choose another in its settings.`)
      app = { ...app, cli: { ...app.cli, command: pick } }
    }
    return { ok: true, data: connect(app, { CHAKRA_ACTOR: u.id, CHAKRA_APP: grant.id, CHAKRA_APP_NAME: grant.name, CHAKRA_APP_VERSION: app.version, CHAKRA_APP_DATA: own, CHAKRA_COMMON_DATA: suite, CHAKRA_DATA_ROOT: data, [`${app.slug.toUpperCase().replace(/-/g, '_')}_STUDIO_HOME`]: data },
      { emit: (channel, d) => views.send?.(wcId(), channel, d), ask: (kind, payload) => (opts.dialog ?? electronDialog(opts.window ?? (() => null)))(kind, payload) }) }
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
    const grant = r.data.granted.find((g) => g.id === appId)
    const app = grant && r.data.installed.find((a) => a.name.toLowerCase() === grant.name.trim().toLowerCase())
    if (!app || !grant) return fail('app_access_denied', 'You do not have access to this app.')
    if (!tabs.some((t) => t.id === appId)) {
      if (tabs.length >= MAX_TABS) return fail('too_many_tabs', `Close a tab first: at most ${MAX_TABS} apps can be open.`)
      let wcId = -1 // the tab's webContents id, known once the view exists; events are for that page only
      const made = await startConn(app, grant, u, () => wcId)
      if (!made.ok) return made
      const conn = made.data
      const wc = views.add(app)
      wcId = wc
      if (conn) conns.set(wc, conn)
      sessions.set(wc, { appId: grant.id, user: u })
      tabs.push({ id: grant.id, name: grant.name, wc, app })
    }
    active = appId
    change()
    return { ok: true, data: { opened: true } }
  })
  const contexts = new Map<number, { projectId: string; page?: string }>() // webContents id -> what that page reported
  let notifyOn = true
  opts.ipc.handle(IPC.appContext, (e, c: unknown) => {
    const id = (e as { sender?: { id?: number } })?.sender?.id ?? -1
    if (!sessions.has(id)) return fail('forbidden', 'Only an app page reports its context.')
    if (typeof (c as { notify?: unknown } | null)?.notify === 'boolean') notifyOn = (c as { notify: boolean }).notify
    const p = (c as { projectId?: unknown } | null)?.projectId
    if (c !== null && typeof c === 'object' && !('projectId' in (c as object))) return { ok: true, data: null }  // a page that only reports its switch leaves its project as it was
    const pg = (c as { page?: unknown } | null)?.page
    if (typeof p === 'string' && p.length > 0 && p.length < 200) contexts.set(id, { projectId: p, ...(typeof pg === 'string' && pg.length < 40 ? { page: pg } : {}) }); else contexts.delete(id)
    return { ok: true, data: null }
  })
  opts.ipc.handle(IPC.appCall, async (e, req: unknown) => {
    const conn = conns.get((e as { sender?: { id?: number } })?.sender?.id ?? -1)
    if (!conn) return fail('no_app_cli', 'This app has no backend of its own.')
    const r = req as { group?: unknown; command?: unknown; payload?: unknown }
    const word = /^[a-z][a-z0-9_-]{0,40}$/i
    if (!r || typeof r.group !== 'string' || typeof r.command !== 'string' || !word.test(r.group) || !word.test(r.command)) return fail('invalid_request', 'group and command must be names')
    const payload = r.payload === undefined ? {} : r.payload
    if (!payload || typeof payload !== 'object' || Array.isArray(payload)) return fail('invalid_request', 'payload must be an object')
    return conn.call(r.group, r.command, payload as Record<string, unknown>)
  })
  opts.ipc.handle(IPC.appInvoke, async (e, req: unknown) => {
    const conn = conns.get((e as { sender?: { id?: number } })?.sender?.id ?? -1)
    if (!conn) return fail('no_app_main', 'This app has no main module.')
    const r = req as { channel?: unknown; args?: unknown }
    if (!r || typeof r.channel !== 'string' || !/^[a-z][a-z0-9:._-]{0,60}$/i.test(r.channel) || r.channel.includes('..')) return fail('invalid_request', 'channel must be a name')
    const args = r.args === undefined ? [] : r.args
    if (!Array.isArray(args) || args.length > 20) return fail('invalid_request', 'args must be a short list')
    return conn.invoke(r.channel, args)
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
  /** The suite tab a shell-less sender (the suite's own page, or a member inside it) belongs to. */
  const suiteTab = (e: unknown) => tabs.find((t) => t.wc === ((e as { sender?: { id?: number } })?.sender?.id ?? -1) && t.app.suite)
  opts.ipc.handle(IPC.suiteMembers, async (e) => {
    const t = suiteTab(e)
    const u = t && sessions.get(t.wc)?.user
    if (!t || !u) return fail('forbidden', 'Only a suite app can list its apps.')
    const r = await launchable(u.id)
    return r.ok ? { ok: true, data: r.data.memberApps.filter((m) => t.app.suite!.includes(m.name.trim().toLowerCase())) } : r
  })
  opts.ipc.handle(IPC.suiteOpen, async (e, appId: unknown) => {
    const t = suiteTab(e)
    const u = t && sessions.get(t.wc)?.user
    if (!t || !u || typeof appId !== 'string') return fail('forbidden', 'Only a suite app can open its apps.')
    const r = await launchable(u.id)
    if (!r.ok) return r
    const grant = r.data.memberApps.find((g) => g.id === appId && t.app.suite!.includes(g.name.trim().toLowerCase()))
    const member = grant && r.data.installed.find((a) => a.name.toLowerCase() === grant.name.trim().toLowerCase())
    if (!grant || !member) return fail('app_access_denied', 'You do not have access to this app.')
    const made = await startConn(member, grant, u, () => t.wc)
    if (!made.ok) return made
    if (t.inside) { void conns.get(t.wc)?.close(); conns.delete(t.wc) } else if (conns.has(t.wc)) { t.home = conns.get(t.wc); conns.delete(t.wc) } // the suite's own backend waits while a member shows
    if (made.data) conns.set(t.wc, made.data)
    sessions.set(t.wc, { appId: grant.id, user: u })
    t.inside = grant.name
    views.go?.(t.wc, member)
    views.publish(state())
    return { ok: true, data: { opened: true } }
  })
  opts.ipc.handle(IPC.tabsHome, (e, id: unknown) => {
    const denied = shellOnly(e)
    if (denied) return denied
    const t = tabs.find((x) => x.id === id && x.app.suite)
    if (!t) return fail('not_found', 'That tab is not a suite.')
    if (t.inside) {
      void conns.get(t.wc)?.close(); conns.delete(t.wc)
      if (t.home) conns.set(t.wc, t.home)
      t.home = undefined; t.inside = undefined
      sessions.set(t.wc, { appId: t.id, user: sessions.get(t.wc)?.user ?? null })
      views.go?.(t.wc, t.app)
    }
    return { ok: true, data: change() }
  })
  const sessionFor = (sender: unknown): AppSession => sessions.get((sender as { id?: number })?.id ?? -1) ?? { appId: '', user: null }
  opts.ipc.handle(IPC.session, (e) => sessionFor((e as { sender?: unknown })?.sender))
  const dataSourceFor = (s: unknown): 'virtual' | undefined => tabs.find((t) => t.wc === ((s as { id?: number })?.id ?? -1))?.app.dataSource
  return { appIdFor: (s) => sessionFor(s).appId, broadcast: (channel, data) => tabs.forEach((t) => views.send?.(t.wc, channel, data)), activeContext: () => { const t = tabs.find((x) => x.id === active); return (t && contexts.get(t.wc)) || null }, notifyOn: () => notifyOn, dataSourceFor, sessionFor, isApp: (s) => sessions.has((s as { id?: number })?.id ?? -1) }
}
