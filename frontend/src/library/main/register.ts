import { ACTOR_SCOPED, APP_SCOPED, IPC, LONG_OPS, OPS } from '../shared/contract'
import type { CliConfig, Envelope, Op } from '../shared/contract'
import { runCli, validateCliPath, verifyCli } from './cliClient'
import { closeConnection, connectionFor } from './connection'
import { createCliConfigStore } from './cliConfigStore'
import { knowledgeJob } from './knowledgeJobs'

export interface IpcLike {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any -- Electron handler args are untyped
  handle(channel: string, listener: (event: unknown, ...args: any[]) => unknown): void
}
export interface RegisterOptions {
  /** Identifies the consuming app to the CLI (availability and feature checks). A function picks it per calling window (a host with embedded apps). */
  appId: string | ((sender: unknown) => string)
  /** The data source of the sender's page ('virtual' inside Riddhi); decided here, never by the renderer. */
  dataSource?: (sender: unknown) => 'virtual' | undefined
  /** The signed-in employee behind a calling window; sent as `actorId` for project operations, which the CLI checks against the project's roles. */
  actorId?: (sender: unknown) => string
  /** The host's own name in the sheet's App tab; the CLI resolves its id from the synced sheet when `appId` is empty. */
  hostName?: string
  /** Whether a calling window is Chakra's own, not an app's: there the actor is whoever signed in to Chakra. */
  isShell?: (sender: unknown) => boolean
  /** Directory for the CLI location file. Defaults to Electron's userData. */
  configDir?: string
  /** Optional bundled CLI, verified when no user selection exists. */
  defaultCliPath?: string
  /** Opens a file picker for the CLI executable; null when cancelled. Without it the Choose button does nothing. */
  chooseFile?: () => Promise<string | null>
  ipc?: IpcLike
  /** Veto an operation for a calling window (for example, only the host window may change preferences). */
  allow?: (op: string, sender: unknown) => boolean
  /** Send an event to every window. Defaults to all Electron web contents. */
  broadcast?: (channel: string, data: unknown) => void
}

const fail = (code: string, message: string): Envelope<never> => ({ ok: false, error: { code, message } })

/** What `registerChakra` hands back, for hosts that need the resolved CLI. */
export interface ChakraHandle {
  cliPath: () => Promise<string | null>
}

export const registerChakra = (opts: RegisterOptions): ChakraHandle => {
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  const electron = opts.ipc && opts.configDir ? null : require('electron')
  const ipc: IpcLike = opts.ipc ?? electron.ipcMain
  const broadcast = opts.broadcast ?? ((channel: string, data: unknown) => electron?.webContents?.getAllWebContents?.().forEach((c: { send(c: string, d: unknown): void }) => c.send(channel, data)))
  const inflight = new Map<string, Promise<Envelope<unknown>>>()
  const store = createCliConfigStore(opts.configDir ?? electron.app.getPath('userData'))

  // The bundled CLI is checked once per run (it is what a first start and a broken saved location fall back to).
  let bundled: Promise<CliConfig | null> | undefined
  const bundledConfig = (): Promise<CliConfig | null> => {
    const p = opts.defaultCliPath
    if (!p) return Promise.resolve(null)
    bundled ??= verifyCli(p).then((r) => (r.ok && r.data.healthy ? { cliPath: p, version: r.data.version, verifiedAt: Date.now() } : null))
    return bundled
  }
  const resolvedConfig = async (): Promise<CliConfig> => {
    const saved = store.get()
    if (saved.cliPath && validateCliPath(saved.cliPath) === null) return saved
    return (await bundledConfig()) ?? saved // saved location gone or never set: use the bundled CLI, else show the saved one so it can be fixed
  }

  electron?.app?.on?.('will-quit', () => { void closeConnection() }) // stop the persistent CLI session with the app

  ipc.handle(IPC.cliGet, () => resolvedConfig())
  ipc.handle(IPC.cliVerify, (_e, path: unknown) =>
    typeof path === 'string' ? verifyCli(path) : fail('invalid_request', 'path must be a string')
  )
  ipc.handle(IPC.cliChoose, async () => (await opts.chooseFile?.()) ?? null)
  ipc.handle(IPC.cliStatus, async () => {
    const p = (await resolvedConfig()).cliPath
    return p ? verifyCli(p, connectionFor(p)) : fail('cli_unavailable', 'CLI location is not configured')
  })
  ipc.handle(IPC.cliSave, async (_e, path: unknown) => {
    if (typeof path !== 'string') return fail('invalid_request', 'path must be a string')
    const r = await verifyCli(path) // re-verify in main: never trust the renderer's earlier result
    if (r.ok && !r.data.healthy) return fail('config_missing', 'CLI health checks failed')
    if (r.ok) store.set({ cliPath: path, version: r.data.version, verifiedAt: Date.now() })
    return r
  })
  let shellUser = '' // kept after sign-out: the sign-in screen calls nothing, and the next sign-in replaces it
  ipc.handle(IPC.call, async (e, req: unknown) => {
    const { op, payload } = (req ?? {}) as { op?: string; payload?: unknown }
    if (typeof op !== 'string' || !(op in OPS)) return fail('invalid_request', 'unknown operation')
    if (opts.allow && !opts.allow(op, (e as { sender?: unknown })?.sender)) return fail('forbidden', 'This operation is not available to this window.')
    const cliPath = (await resolvedConfig()).cliPath
    if (!cliPath) return fail('cli_unavailable', 'CLI location is not configured')
    const body: Record<string, unknown> =
      payload && typeof payload === 'object' && !Array.isArray(payload) ? { ...(payload as object) } : {}
    if (APP_SCOPED.has(op as Op)) { // the renderer cannot choose its app identity
      const id = typeof opts.appId === 'string' ? opts.appId : opts.appId((e as { sender?: unknown })?.sender)
      delete body.appId; delete body.appName
      if (id) body.appId = id
      else if (opts.hostName) body.appName = opts.hostName
    }
    if (ACTOR_SCOPED.has(op as Op)) { // who is acting is decided here, never by the renderer
      delete body.actorId
      const from = (e as { sender?: unknown })?.sender
      const who = opts.actorId?.(from) || (opts.isShell?.(from) ? shellUser : '')
      if (!who) return fail('forbidden', 'Sign in to use projects.')
      body.actorId = who
    }
    delete body.dataSource
    if (op === 'knowledge.jobStart' || op === 'knowledge.jobStatus' || op === 'knowledge.jobStop') return knowledgeJob(op, cliPath, body) // carried out here, in the background of the page
    const source = opts.dataSource?.((e as { sender?: unknown })?.sender)
    if (source) body.dataSource = source
    const [group, command] = OPS[op as Op]
    const timeout = op === 'studio.taskRun' || op === 'studio.planRun' || op === 'studio.sprintRun' || op === 'studio.portraitGenerate' || op === 'dhi.review' || op === 'dhi.talk' || op === 'studio.chat' || op === 'dhi.productReport' || op === 'dhi.planDraft' || op === 'dhi.planDiscuss' || op === 'dhi.planCompare' || op === 'dhi.sheetFill' || op === 'dhi.meetingHold' || op === 'dhi.cycleAdvance' || op === 'service.work' || op === 'knowledge.gapDiscuss' || op === 'knowledge.gapDraft' || op === 'dhi.chatSend' || op === 'dhi.chatDecide' || op === 'sources.map' || op === 'studio.reportAudit' || op === 'studio.plotKnowledgeLink' ? 900_000 : op === 'studio.benchmarkJudge' || op === 'dhi.advise' || op === 'dhi.intake' ? 1_900_000 : LONG_OPS.has(op as Op) ? 180_000 : 30_000
    // a call that may take minutes goes to its own CLI session, so it never holds the quick calls of any app
    const go = (): Promise<Envelope<unknown>> => runCli(cliPath, group, command, body, timeout, timeout > 30_000 || op === 'studio.portraitGet' || op === 'dhi.tick')  // pictures (dozens of small reads) and Dhi's bot round (waits ~4 s for Telegram, over and over) would each hold every other call
    let r: Envelope<unknown>
    if (op === 'sync.run' || op === 'attendance.sync' || op === 'project.sync') { // several apps opening at once share one running sync instead of queueing one each
      const key = op + JSON.stringify(body)
      let running = inflight.get(key)
      if (!running) { running = go().finally(() => inflight.delete(key)); inflight.set(key, running) }
      r = await running
    } else r = await go()
    if (r.ok && (op === 'auth.login' || op === 'auth.local') && opts.isShell?.((e as { sender?: unknown })?.sender)) shellUser = (r.data as { user?: { id?: string } }).user?.id ?? ''
    if (r.ok && op === 'prefs.set') broadcast(IPC.prefsChanged, r.data) // every open app follows the change
    return r
  })
  return { cliPath: async () => (await resolvedConfig()).cliPath }
}
