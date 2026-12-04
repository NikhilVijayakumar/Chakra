import { spawn, execFile } from 'node:child_process'
import type { ChildProcess } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { dirname, extname, isAbsolute } from 'node:path'
import { IPC } from '../shared/contract'
import type { Envelope, HelperInfo } from '../shared/contract'
import type { IpcLike } from './register'

/** One helper program of a variant, from its `helpers.json` (per machine: it holds local paths, so it is not in the repo). */
export interface HelperDef { id: string; name: string; description?: string; command: string; args?: string[]; cwd?: string; /** Probed with GET while starting; any HTTP answer means ready. */ url?: string }

const LOG_LINES = 300
const fail = (code: string, message: string): Envelope<never> => ({ ok: false, error: { code, message } })

/** Reads helpers.json: `{ "helpers": [ ... ] }`. A missing or broken file means no helpers; an entry that is not usable is skipped. */
export const readHelpers = (file: string): HelperDef[] => {
  if (!existsSync(file)) return []
  try {
    const list = (JSON.parse(readFileSync(file, 'utf8')) as { helpers?: unknown }).helpers
    if (!Array.isArray(list)) return []
    const seen = new Set<string>()
    return list.filter((h): h is HelperDef => {
      const d = h as Partial<HelperDef>
      const ok = !!d && typeof d.id === 'string' && /^[a-z][a-z0-9_-]{0,40}$/i.test(d.id) && !seen.has(d.id) && typeof d.name === 'string' && typeof d.command === 'string' && isAbsolute(d.command) &&
        (d.args === undefined || (Array.isArray(d.args) && d.args.every((a) => typeof a === 'string'))) && (d.cwd === undefined || (typeof d.cwd === 'string' && isAbsolute(d.cwd))) && (d.url === undefined || /^https?:\/\//i.test(String(d.url)))
      if (ok) seen.add(d.id as string)
      return ok
    })
  } catch { return [] }
}

interface Running { child: ChildProcess; startedAt: number; exitCode?: number | null; ready: boolean; log: string[]; probe?: NodeJS.Timeout }

/** Starts, watches and stops the variant's helper programs. Only ids from the file can be started; the page never sends a command. */
export class HelperHost {
  private runs = new Map<string, Running>()
  constructor(private defs: () => HelperDef[], private probe: (url: string) => Promise<boolean> = defaultProbe) {}

  list(): HelperInfo[] {
    return this.defs().map((d) => {
      const r = this.runs.get(d.id)
      const alive = !!r && r.exitCode === undefined
      return { id: d.id, name: d.name, description: d.description ?? '', url: d.url ?? null, state: !r ? 'stopped' : !alive ? 'exited' : r.ready || !d.url ? 'running' : 'starting', pid: alive ? r.child.pid ?? null : null, exitCode: r && !alive ? r.exitCode ?? null : null }
    })
  }

  start(id: string): Envelope<HelperInfo[]> {
    const d = this.defs().find((x) => x.id === id)
    if (!d) return fail('not_found', 'No such helper.')
    const old = this.runs.get(id)
    if (old && old.exitCode === undefined) return fail('already_running', `${d.name} is already running.`)
    if (!existsSync(d.command)) return fail('not_installed', `${d.name} was not found at its configured path.`)
    const ext = extname(d.command).toLowerCase()
    const cwd = d.cwd ?? dirname(d.command)
    let child: ChildProcess
    try {
      // .bat and .cmd need the shell; the path is quoted whole so a space in it is safe
      child = ext === '.bat' || ext === '.cmd'
        ? spawn(`"${d.command}"`, (d.args ?? []).map((a) => `"${a.replace(/"/g, '')}"`), { cwd, shell: true, windowsHide: true })
        : spawn(d.command, d.args ?? [], { cwd, windowsHide: true })
    } catch (e) { return fail('start_failed', (e as Error).message) }
    const run: Running = { child, startedAt: Date.now(), ready: false, log: [] }
    const add = (chunk: Buffer): void => {
      run.log.push(...chunk.toString('utf8').split(/\r?\n/).filter((l) => l.length > 0))
      if (run.log.length > LOG_LINES) run.log.splice(0, run.log.length - LOG_LINES)
    }
    child.stdout?.on('data', add)
    child.stderr?.on('data', add)
    child.on('error', (e) => { run.log.push(`error: ${e.message}`); run.exitCode = -1 })
    child.on('exit', (code) => { run.exitCode = code ?? -1; if (run.probe) clearInterval(run.probe) })
    if (d.url) {
      const url = d.url
      run.probe = setInterval(() => { void this.probe(url).then((up) => { if (up) { run.ready = true; if (run.probe) clearInterval(run.probe) } }) }, 1500)
    }
    this.runs.set(id, run)
    return { ok: true, data: this.list() }
  }

  async stop(id: string): Promise<Envelope<HelperInfo[]>> {
    const r = this.runs.get(id)
    if (r && r.exitCode === undefined) await kill(r.child)
    return { ok: true, data: this.list() }
  }

  log(id: string): Envelope<string[]> {
    return this.defs().some((d) => d.id === id) ? { ok: true, data: [...(this.runs.get(id)?.log ?? [])] } : fail('not_found', 'No such helper.')
  }

  /** Karma quits: what this window started goes with it. */
  async stopAll(): Promise<void> {
    await Promise.all([...this.runs.entries()].filter(([, r]) => r.exitCode === undefined).map(([, r]) => kill(r.child)))
  }
}

const defaultProbe = async (url: string): Promise<boolean> => {
  try { await fetch(url, { signal: AbortSignal.timeout(1200) }); return true } catch { return false }
}

/** The whole process tree: a .bat starts python under cmd, and ending only cmd would leave the server running. */
const kill = (child: ChildProcess): Promise<void> => new Promise((done) => {
  if (!child.pid) return done()
  const timer = setTimeout(done, 5000)
  child.once('exit', () => { clearTimeout(timer); done() })
  if (process.platform === 'win32') execFile('taskkill', ['/pid', String(child.pid), '/T', '/F'], () => undefined)
  else child.kill('SIGTERM')
})

export const registerHelpers = (ipc: IpcLike, host: HelperHost, allow: (sender: unknown) => boolean): void => {
  const guard = <T>(e: unknown, run: () => T | Promise<T>): T | Promise<T> | Envelope<never> => (allow(e) ? run() : fail('forbidden', 'Only the Chakra window can do this.'))
  const id = (v: unknown): string => (typeof v === 'string' ? v : '')
  ipc.handle(IPC.helpersList, (e) => guard(e, () => ({ ok: true, data: host.list() })))
  ipc.handle(IPC.helpersStart, (e, v: unknown) => guard(e, () => host.start(id(v))))
  ipc.handle(IPC.helpersStop, (e, v: unknown) => guard(e, () => host.stop(id(v))))
  ipc.handle(IPC.helpersLog, (e, v: unknown) => guard(e, () => host.log(id(v))))
}
