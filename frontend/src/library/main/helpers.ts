import { spawn, execFile } from 'node:child_process'
import type { ChildProcess } from 'node:child_process'
import { existsSync, readFileSync, renameSync } from 'node:fs'
import { dirname, extname, isAbsolute } from 'node:path'
import { IPC } from '../shared/contract'
import type { Envelope, HelperInfo, HelperInput } from '../shared/contract'
import type { IpcLike } from './register'

/** One helper program of a variant, from its `helpers.json` (per machine: it holds local paths, so it is not in the repo). */
export interface HelperDef { id: string; name: string; description?: string; command: string; args?: string[]; cwd?: string; /** Probed with GET while starting; any HTTP answer means ready. */ url?: string }

const LOG_LINES = 300
const fail = (code: string, message: string): Envelope<never> => ({ ok: false, error: { code, message } })

/** Reads a helpers file: `{ "helpers": [ ... ] }` (the owner's own file uses `apps`). A missing or broken file means none; an entry that is not usable is skipped. */
export const readHelpers = (file: string, key: 'helpers' | 'apps' = 'helpers'): HelperDef[] => {
  if (!existsSync(file)) return []
  try {
    const list = (JSON.parse(readFileSync(file, 'utf8')) as Record<string, unknown>)[key]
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

/** Where the owner's own programs are kept: Chakra's registry in its database (not the cache), so clearing the cache does not remove them. */
export interface ExternalStore {
  list(): Promise<HelperDef[]>
  save(input: { id?: string; name: string; description: string; command: string; args: string[]; cwd: string; url: string }): Promise<Envelope<HelperDef[]>>
  remove(id: string): Promise<Envelope<HelperDef[]>>
}

interface Running { child: ChildProcess; startedAt: number; exitCode?: number | null; ready: boolean; log: string[]; probe?: NodeJS.Timeout }

/** Starts, watches and stops the variant's helper programs. Only ids from the file can be started; the page never sends a command. */
export class HelperHost {
  private runs = new Map<string, Running>()
  private cached: HelperDef[] = []
  /** `seed` are the variant's own entries (read only); `store` holds what the owner adds in the External apps tab. */
  constructor(private seed: () => HelperDef[], private probe: (url: string) => Promise<boolean> = defaultProbe, private store?: ExternalStore) {}

  private defs(): HelperDef[] { const s = this.seed(); return [...s, ...this.cached.filter((m) => !s.some((x) => x.id === m.id))] }

  /** Reads the owner's programs from the store; called before a list. A store that cannot be reached leaves the last answer. */
  async reload(): Promise<void> {
    if (!this.store) return
    try { this.cached = await this.store.list() } catch { /* keep what we had */ }
  }

  list(): HelperInfo[] {
    const builtin = new Set(this.seed().map((d) => d.id))
    return this.defs().map((d) => {
      const r = this.runs.get(d.id)
      const alive = !!r && r.exitCode === undefined
      return { id: d.id, name: d.name, description: d.description ?? '', url: d.url ?? null, command: d.command, args: d.args ?? [], cwd: d.cwd ?? '', builtin: builtin.has(d.id), state: !r ? 'stopped' : !alive ? 'exited' : r.ready || !d.url ? 'running' : 'starting', pid: alive ? r.child.pid ?? null : null, exitCode: r && !alive ? r.exitCode ?? null : null }
    })
  }

  /** Adds a program (no id) or changes one of the owner's own (id). The page sends text; Chakra's registry checks it and makes the id. */
  async save(input: HelperInput): Promise<Envelope<HelperInfo[]>> {
    if (!this.store) return fail('unsupported', 'Saving is not available here.')
    if (input.id && this.seed().some((d) => d.id === input.id)) return fail('not_found', 'Programs set up for this machine cannot be changed here.')
    const r = this.runs.get(input.id ?? '')
    if (r && r.exitCode === undefined) return fail('running', 'Stop it before changing it.')
    const out = await this.store.save({ id: input.id, name: input.name ?? '', description: input.description ?? '', command: input.command ?? '', args: splitArgs(input.args ?? ''), cwd: input.cwd ?? '', url: input.url ?? '' })
    if (!out.ok) return out
    this.cached = out.data
    return { ok: true, data: this.list() }
  }

  async remove(id: string): Promise<Envelope<HelperInfo[]>> {
    if (!this.store) return fail('unsupported', 'Saving is not available here.')
    if (this.seed().some((d) => d.id === id)) return fail('not_found', 'Programs set up for this machine cannot be removed here.')
    const r = this.runs.get(id)
    if (r && r.exitCode === undefined) return fail('running', 'Stop it before removing it.')
    const out = await this.store.remove(id)
    if (!out.ok) return out
    this.runs.delete(id)
    this.cached = out.data
    return { ok: true, data: this.list() }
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

/** Splits a line of arguments on spaces; double quotes keep a phrase together. */
export const splitArgs = (line: string): string[] => [...line.matchAll(/"([^"]*)"|(\S+)/g)].map((m) => m[1] ?? m[2])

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

/** `pick` opens the system chooser for a program or a folder and gives the chosen path, or null. */
export const registerHelpers = (ipc: IpcLike, host: HelperHost, allow: (sender: unknown) => boolean, pick?: (kind: 'file' | 'folder') => Promise<string | null>): void => {
  const guard = <T>(e: unknown, run: () => T | Promise<T>): T | Promise<T> | Envelope<never> => (allow(e) ? run() : fail('forbidden', 'Only the Chakra window can do this.'))
  const id = (v: unknown): string => (typeof v === 'string' ? v : '')
  ipc.handle(IPC.helpersList, (e) => guard(e, async () => { await host.reload(); return { ok: true, data: host.list() } }))
  ipc.handle(IPC.helpersStart, (e, v: unknown) => guard(e, () => host.start(id(v))))
  ipc.handle(IPC.helpersStop, (e, v: unknown) => guard(e, () => host.stop(id(v))))
  ipc.handle(IPC.helpersLog, (e, v: unknown) => guard(e, () => host.log(id(v))))
  ipc.handle(IPC.helpersSave, (e, v: unknown) => guard(e, () => (v && typeof v === 'object' ? host.save(v as HelperInput) : fail('invalid', 'Nothing to save.'))))
  ipc.handle(IPC.helpersRemove, (e, v: unknown) => guard(e, () => host.remove(id(v))))
  ipc.handle(IPC.helpersPick, (e, v: unknown) => guard(e, async (): Promise<Envelope<string | null>> => ({ ok: true, data: pick ? await pick(v === 'folder' ? 'folder' : 'file') : null })))
}

/** The programs the owner added before the registry held them sat in a file in user data: move them in once (only when the registry has none), then set the file aside. */
export const importExternalApps = async (store: ExternalStore, file: string): Promise<number> => {
  if (!existsSync(file)) return 0
  try {
    if ((await store.list()).length) return 0
    let n = 0
    for (const d of readHelpers(file, 'apps')) {
      const r = await store.save({ name: d.name, description: d.description ?? '', command: d.command, args: d.args ?? [], cwd: d.cwd ?? '', url: d.url ?? '' })
      if (r.ok) n++
    }
    renameSync(file, `${file}.imported`)
    return n
  } catch { return 0 }
}
