import type { Bridge } from '@nikhilvijayakumar/adhara-bridge'
import { existsSync } from 'node:fs'
import { dirname, join } from 'node:path'
import type { Envelope } from '../shared/contract'

/** The bridge is ESM-only and this library compiles to CommonJS, so load it with a native dynamic import. */
type BridgeModule = typeof import('@nikhilvijayakumar/adhara-bridge')
let loadBridge = (): Promise<BridgeModule> =>
  (new Function('s', 'return import(s)') as (s: string) => Promise<BridgeModule>)('@nikhilvijayakumar/adhara-bridge')
/** Test seam: a test runner's VM cannot run native dynamic imports, so it supplies its own loader. */
export const setBridgeLoader = (fn: () => Promise<BridgeModule>): void => { loadBridge = fn }

const fail = (code: string, message: string): Envelope<never> => ({ ok: false, error: { code, message } })

/** `group` + `command` -> adhara action name (hyphens are not allowed in action names). */
export const actionName = (group: string, command: string): string => `${group}.${command.replace(/-/g, '_')}`

/**
 * Framework protocol codes are UPPER_CASE; Chakra domain codes are lower_case and pass through unchanged.
 * Anything else the framework or bridge reports becomes a stable library code.
 */
export const mapBridgeError = (e: unknown): Envelope<never> => {
  const err = e as { code?: unknown; message?: unknown; details?: unknown }
  if (!(e instanceof Error) || typeof err.code !== 'string') return fail('internal', 'Unexpected CLI failure')
  const code = err.code
  const message = String(err.message)
  if (code === code.toLowerCase()) return fail(code, message)
  if (code === 'BRIDGE_TIMEOUT') return fail('cli_timeout', 'The CLI did not respond in time')
  if (code === 'ACTION_VALIDATION_FAILED') return fail('invalid_request', typeof err.details === 'string' ? err.details : 'invalid request')
  if (code === 'ACTION_NOT_FOUND') return fail('cli_incompatible', 'The CLI does not support this operation')
  if (code === 'BRIDGE_PROTOCOL_UNSUPPORTED') return fail('cli_incompatible', 'The CLI does not speak the adhara protocol')
  if (code.startsWith('BRIDGE_')) return fail('cli_unavailable', 'Cannot reach the CLI')
  return fail('internal', 'The CLI reported an internal error')
}

let launcher: ((cliPath: string) => { command: string; args: string[] } | undefined) | null = null
/** Test seam: lets a test run a fixture script through Node (Windows cannot execute extensionless scripts). */
export const setLauncher = (fn: typeof launcher): void => { launcher = fn }

export interface ConnectionOptions {
  /** Test seam: replaces the executable and arguments (default: `<cliPath> --persistent`). */
  command?: string
  args?: string[]
  /** Extra environment for the session (an app's own CLI gets its actor and data folders this way). */
  env?: Record<string, string>
  /** An app's own CLI: do not point it at Chakra's CLI config file. */
  plain?: boolean
}

/**
 * One persistent adhara-sutra session with the Chakra CLI. The bridge lives in the main process only; the renderer
 * can only name an allowlisted operation. The session starts on first use and restarts after the CLI exits.
 */
export class ChakraConnection {
  private bridge: Bridge | null = null
  private starting: Promise<Bridge> | null = null

  constructor(
    readonly cliPath: string,
    private readonly options: ConnectionOptions = {}
  ) {}

  private start(): Promise<Bridge> {
    if (this.bridge) return Promise.resolve(this.bridge)
    this.starting ??= (async () => {
      const env: Record<string, string> = {}
      const cliConfig = join(dirname(this.cliPath), 'config', '.env')
      if (!this.options.plain && !process.env.CHAKRA_ENV_FILE && existsSync(cliConfig)) env.CHAKRA_ENV_FILE = cliConfig
      Object.assign(env, this.options.env)
      const launch = launcher?.(this.cliPath)
      const { Bridge } = await loadBridge()
      const bridge = new Bridge({
        command: this.options.command ?? launch?.command ?? this.cliPath,
        args: this.options.args ?? launch?.args ?? ['--persistent'],
        env,
        defaultTimeoutMs: 30_000
      })
      bridge.on('exit', () => { if (this.bridge === bridge) this.bridge = null })
      bridge.on('processError', () => { if (this.bridge === bridge) this.bridge = null })
      bridge.on('stderr', () => undefined) // diagnostics are redacted JSON; never forwarded to the renderer
      try {
        await bridge.start({ timeoutMs: 20_000 })
      } catch (e) {
        await bridge.close().catch(() => undefined)
        throw e
      }
      this.bridge = bridge
      return bridge
    })().finally(() => { this.starting = null })
    return this.starting
  }

  /** Requests in progress on this session: the pool hands a new long request to an idle one. */
  active = 0

  async call(group: string, command: string, payload: Record<string, unknown> = {}, timeoutMs = 30_000): Promise<Envelope<unknown>> {
    this.active += 1
    try {
      const bridge = await this.start()
      return { ok: true, data: await bridge.request(actionName(group, command), payload, { timeoutMs }) }
    } catch (e) {
      return mapBridgeError(e)
    } finally {
      this.active -= 1
    }
  }

  async close(): Promise<void> {
    const b = this.bridge ?? (await this.starting?.catch(() => null)) ?? null
    this.bridge = null
    await b?.close().catch(() => undefined)
  }
}

let current: ChakraConnection | null = null

/** The shared connection for a CLI path; selecting another path closes the previous session. */
export const connectionFor = (cliPath: string): ChakraConnection => {
  if (current?.cliPath !== cliPath) {
    void current?.close()
    current = new ChakraConnection(cliPath)
  }
  return current
}

/** Sessions for the work that takes minutes (a task run, a chat, a knowledge story): the shared session answers one request at a time, so a long one there would hold every screen (it shows "did not respond in time").
 * Each session is its own CLI process, so long runs of several apps go side by side; the databases they share are made for that (a write waits a few seconds for another's, then fails). */
const POOL_SIZE = 4
let runners: ChakraConnection[] = []
export const runnerFor = (cliPath: string): ChakraConnection => {
  if (runners.length && runners[0].cliPath !== cliPath) {
    for (const r of runners) void r.close()
    runners = []
  }
  const free = runners.find((r) => r.active === 0)
  if (free) return free
  if (runners.length < POOL_SIZE) {
    const made = new ChakraConnection(cliPath)
    runners.push(made)
    return made
  }
  return runners.reduce((a, b) => (b.active < a.active ? b : a))
}

export const closeConnection = async (): Promise<void> => {
  const c = current
  const rs = runners
  current = null
  runners = []
  await Promise.all([c?.close(), ...rs.map((r) => r.close())])
}
