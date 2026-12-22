// The Chakra shell: signs the user in, lists the installed apps they may open, and runs each in its own window
// with the Chakra bridge. Apps never touch the CLI directly; their appId is set here, per window.
import { app, BrowserWindow, dialog, ipcMain, Notification } from 'electron'
import { spawn, type ChildProcess } from 'node:child_process'
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { dirname, isAbsolute, join, resolve } from 'node:path'
import { HelperHost, createRegistryClient, importExternalApps, prepareAppHost, readHelpers, registerAppHost, registerChakra, registerHelpers, registerRegistry, startEventFeed } from '../library/main'
import type { AppHost, FeedEvent } from '../library/main'
import { SHELL_ONLY } from '../library/shared/contract'
import type { Op } from '../library/shared/contract'

const resources = app.isPackaged ? process.resourcesPath : process.env.CHAKRA_RESOURCES_DIR ?? process.cwd()
// One Chakra ships several variants (Dharma, Karma), each a folder of apps under apps/ with a variant.json. Launch picks one
// (`--variant=<name>` or CHAKRA_VARIANT), and each runs as its own application with its own name and user-data folder.
const appsRoot = process.env.CHAKRA_APPS_DIR ?? join(resources, 'apps')
const shipped = existsSync(appsRoot) ? readdirSync(appsRoot).filter((d) => existsSync(join(appsRoot, d, 'variant.json'))).sort() : []
const asked = process.argv.find((a) => a.startsWith('--variant='))?.slice('--variant='.length) ?? process.env.CHAKRA_VARIANT
const variant = asked && shipped.includes(asked) ? asked : shipped[0]
const appsDir = variant ? join(appsRoot, variant) : appsRoot
const meta: { name?: string; hostAppName?: string; standalone?: boolean } = variant ? JSON.parse(readFileSync(join(appsDir, 'variant.json'), 'utf8')) : {}
if (meta.name) app.setName(meta.name)
const hostAppName = process.env.CHAKRA_HOST_APP_NAME ?? meta.hostAppName ?? 'Chakra' // the variant's own row in the sheet's App tab, found by name (its id is read from the synced sheet)
const exe = process.platform === 'win32' ? 'chakra.exe' : 'chakra'
// Dev runs read the repo .env (the one place all settings live); a packaged CLI keeps its own config/.env.
const devEnv = [join(process.cwd(), '..', '.env'), join(process.cwd(), '.env')].find(existsSync)
if (devEnv) {
  for (const line of readFileSync(devEnv, 'utf8').split(/\r?\n/)) {
    const m = /^\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.*?)\s*$/.exec(line)
    if (!m || m[1] in process.env) continue
    let v = m[2].replace(/^(["'])(.*)\1$/, '$2')
    // like the CLI: a relative *_PATH (or CHAKRA_HOME) is relative to the .env file, not to wherever the app was started
    if ((m[1].endsWith('_PATH') || m[1] === 'CHAKRA_HOME') && v && !isAbsolute(v) && !/^[A-Za-z]:[\\/]/.test(v)) v = resolve(dirname(devEnv), v)
    process.env[m[1]] = v
  }
}
// The CLI installed with the app, else (dev) the one scripts/build.py wrote under CHAKRA_DEV_DIR.
const cliDirs = [join(resources, 'Chakra-CLI'), process.env.CHAKRA_DEV_DIR && join(process.env.CHAKRA_DEV_DIR, 'Chakra', 'Chakra-CLI')]
const bundledCli = process.env.CHAKRA_CLI ?? cliDirs.filter((d): d is string => !!d).map((d) => join(d, exe)).find(existsSync) ?? join(resources, 'Chakra-CLI', exe)
if (!process.env.CHAKRA_ENV_FILE) {
  const envFile = [join(bundledCli, '..', 'config', '.env'), devEnv].find((f) => f && existsSync(f))
  if (envFile) process.env.CHAKRA_ENV_FILE = envFile // connection.ts passes it on to the CLI session
}
// Apps' own backends read the data folder too, and inherit it from here: only that one setting is taken from the env file.
const envFile = process.env.CHAKRA_ENV_FILE
if (!process.env.CHAKRA_HOME && envFile && existsSync(envFile)) {
  const home = /^\s*CHAKRA_HOME\s*=\s*(.*?)\s*$/m.exec(readFileSync(envFile, 'utf8'))?.[1].replace(/^(["'])(.*)\1$/, '$2')
  if (home) process.env.CHAKRA_HOME = isAbsolute(home) || /^[A-Za-z]:[\\/]/.test(home) ? home : resolve(dirname(envFile), home)
}
const preload = join(__dirname, '../preload/index.js')

prepareAppHost()
const ref: { host?: AppHost } = {}
const chakra = registerChakra({
  appId: (sender) => ref.host?.appIdFor(sender) ?? '',
  dataSource: (sender) => ref.host?.dataSourceFor(sender),
  actorId: (sender) => ref.host?.sessionFor(sender).user?.id ?? '',
  hostName: hostAppName,
  isShell: (sender) => !ref.host?.isApp(sender),
  allow: (op, sender) => !SHELL_ONLY.has(op as Op) || !ref.host?.isApp(sender), // theme, language, cache clearing and the Google sign-in are Chakra-only
  defaultCliPath: existsSync(bundledCli) ? bundledCli : undefined,
  chooseFile: async () => {
    const options = { properties: ['openFile' as const], filters: process.platform === 'win32' ? [{ name: 'chakra', extensions: ['exe'] }] : [] }
    const r = win ? await dialog.showOpenDialog(win, options) : await dialog.showOpenDialog(options)
    return r.canceled ? null : r.filePaths[0] ?? null
  }
})
// What Chakra knows about the apps lives in its database (not the cache): each app's CLI, the one data folder, and the external programs
const registry = createRegistryClient(chakra.cliPath)
registerRegistry(ipcMain, registry, (sender) => !ref.host?.isApp(sender))
// External programs (ComfyUI, audio.cpp ...): the machine's own from helpers.json beside variant.json (read only), the owner's from the registry; they stop with the window
const helpers = new HelperHost(() => readHelpers(join(appsDir, 'helpers.json')), undefined, registry.external)
registerHelpers(ipcMain, helpers, (sender) => !ref.host?.isApp(sender), async (kind) => {
  const options = { properties: [kind === 'folder' ? ('openDirectory' as const) : ('openFile' as const)] }
  const r = win ? await dialog.showOpenDialog(win, options) : await dialog.showOpenDialog(options)
  return r.canceled ? null : r.filePaths[0] ?? null
})
app.on('before-quit', () => { void helpers.stopAll() })
// programs added before the registry held them (a file in user data) are moved in once
void importExternalApps(registry.external, join(app.getPath('userData'), 'external-apps.json'))
let win: BrowserWindow | null = null
ref.host = registerAppHost({ ipc: ipcMain, appsDir, hostAppName, cliPath: chakra.cliPath, preload, window: () => win, registry, dataRoot: process.env.CHAKRA_APP_DATA_ROOT ?? join(app.getPath('userData'), 'app-data') })

// Studio changes reach the open pages as events (library/main/eventFeed.ts). The page updates itself; a desktop notification is shown
// only when the owner is not looking at that project: the window is not in front, or another project or screen is showing.
const wording = (e: FeedEvent): string => (e.kind.includes('waiting_on_human') ? 'A task is waiting for you' : e.kind.includes('review_ready') ? 'A task is ready for your review' : 'A task is blocked')
const feed = startEventFeed({
  cliPath: chakra.cliPath,
  deliver: (channel, data) => ref.host?.broadcast(channel, data),
  attention: (events) => {
    if (!Notification.isSupported() || ref.host?.notifyOn?.() === false) return  // the page still shows it; the owner may have switched desktop notifications off
    const seen = win?.isFocused() && !win.isMinimized() ? ref.host?.activeContext() : null  // what is on screen, while the window is in front
    // the pages that show tasks and their state: on any other page of the project the toast is still raised
    const looking = seen && (!seen.page || ['overview', 'development', 'quality', 'execution'].includes(seen.page)) ? seen.projectId : undefined
    const byProject = new Map<string, FeedEvent[]>()
    for (const e of events.filter((x) => x.projectId !== looking)) byProject.set(e.projectId, [...(byProject.get(e.projectId) ?? []), e])
    for (const [project, list] of byProject) {  // one notification per project and batch
      const n = new Notification({ title: app.getName(), body: list.length > 1 ? `${list.length} tasks need you in ${list[0].project ?? project}` : `${wording(list[0])} in ${list[0].project ?? project}` })
      n.on('click', () => { win?.show(); win?.focus(); ref.host?.broadcast('plot:open', { projectId: project, ref: list[0].ref }) })
      n.show()
    }
  }
})
app.on('will-quit', () => { feed.stop() })

// The suite's background service: any Chakra window starts it, so no app has to be opened for another's work. It does no
// model work; it ends when this window does (its input closes), and a second window's one waits its turn.
let service: ChildProcess | null = null
const startService = async (): Promise<void> => {
  const cli = await chakra.cliPath()
  if (!cli) return
  service = spawn(cli, ['background'], { stdio: ['pipe', 'ignore', 'ignore'], windowsHide: true, env: { ...process.env, CHAKRA_APPS_DIR: appsRoot } })
  service.on('error', () => { service = null }) // a CLI that cannot start must not take the window with it
}
app.on('will-quit', () => { service?.kill() })
app.whenReady().then(() => {
  if (process.platform === 'win32') app.setAppUserModelId(app.getName())  // Windows shows a toast under the app's name only with an id
  void startService()
  win = new BrowserWindow({
    width: 1280,
    height: 800,
    title: app.getName(),
    webPreferences: { preload, contextIsolation: true, sandbox: true }
  })
  if (process.env['ELECTRON_RENDERER_URL']) void win.loadURL(process.env['ELECTRON_RENDERER_URL'])
  else void win.loadFile(existsSync(join(appsDir, 'shell', 'index.html')) ? join(appsDir, 'shell', 'index.html') : join(__dirname, '../renderer/index.html'), meta.standalone ? { query: { standalone: '1' } } : {}) // a variant may bring its own window UI
})
app.on('window-all-closed', () => app.quit())
