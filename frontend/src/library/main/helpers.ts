import { spawn, execFile } from 'node:child_process'
import type { ChildProcess } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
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

interface Running { child: ChildProcess; startedAt: number; exitCode?: number | null; ready: boolean; log: string[]; probe?: NodeJS.Timeout }

/** Starts, watches and stops the variant's helper programs. Only ids from the file can be started; the page never sends a command. */
export class HelperHost {
  private runs = new Map<string, Running>()
  /** `seed` are the variant's own entries (read only); `userFile` holds what the owner adds in the External apps tab. */
  constructor(private seed: () => HelperDef[], private probe: (url: string) => Promise<boolean> = defaultProbe, private userFile?: string) {}

  private mine(): HelperDef[] { return this.userFile ? readHelpers(this.userFile, 'apps') : [] }
  private defs(): HelperDef[] { const s = this.seed(); return [...s, ...this.mine().filter((m) => !s.some((x) => x.id === m.id))] }

  list(): HelperInfo[] {
    const builtin = new Set(this.seed().map((d) => d.id))
    return this.defs().map((d) => {
      const r = this.runs.get(d.id)
      const alive = !!r && r.exitCode === undefined
      return { id: d.id, name: d.name, description: d.description ?? '', url: d.url ?? null, command: d.command, args: d.args ?? [], cwd: d.cwd ?? '', builtin: builtin.has(d.id), state: !r ? 'stopped' : !alive ? 'exited' : r.ready || !d.url ? 'running' : 'starting', pid: alive ? r.child.pid ?? null : null, exitCode: r && !alive ? r.exitCode ?? null : null }
    })
  }

  /** Adds a program (no id) or changes one of the owner's own (id). The page sends text; the id is made here. */
  save(input: HelperInput): Envelope<HelperInfo[]> {
    if (!this.userFile) return fail('unsupported', 'Saving is not available here.')
    const name = (input.name ?? '').trim(), command = (input.command ?? '').trim(), cwd = (input.cwd ?? '').trim(), url = (input.url ?? '').trim()
    if (!name || name.length > 60) return fail('invalid', 'Give the program a name of up to 60 characters.')
    if (!isAbsolute(command)) return fail('invalid', 'The program path must be a full path.')
    if (cwd && !isAbsolute(cwd)) return fail('invalid', 'The folder must be a full path.')
    if (url && !/^https?:\/\//i.test(url)) return fail('invalid', 'The address must start with http:// or https://.')
    const all = this.mine()
    const old = input.id ? all.find((x) => x.id === input.id) : undefined
    if (input.id && !old) return fail('not_found', input.id && this.seed().some((d) => d.id === input.id) ? 'Programs set up for this machine cannot be changed here.' : 'No such program.')
    if (old && this.runs.get(old.id)?.exitCode === undefined && this.runs.has(old.id)) return fail('running', 'Stop it before changing it.')
    const taken = new Set(this.defs().map((d) => d.id))
    let id = old?.id ?? ''
    if (!id) {
      const base = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 30) || 'app'
      id = /^[a-z]/.test(base) ? base : `app-${base}`
      for (let n = 2; taken.has(id); n++) id = `${base}-${n}`
    }
    const def: HelperDef = { id, name, description: (input.description ?? '').trim() || undefined, command, args: splitArgs(input.args ?? ''), cwd: cwd || undefined, url: url || undefined }
    if (!def.description) delete def.description
    if (!def.cwd) delete def.cwd
    if (!def.url) delete def.url
    if (!def.args?.length) delete def.args
    const next = old ? all.map((x) => (x.id === id ? def : x)) : [...all, def]
    try { mkdirSync(dirname(this.userFile), { recursive: true }); writeFileSync(this.userFile, JSON.stringify({ apps: next }, null, 2), 'utf8') } catch (e) { return fail('save_failed', (e as Error).message) }
    return { ok: true, data: this.list() }
  }

  remove(id: string): Envelope<HelperInfo[]> {
    if (!this.userFile) return fail('unsupported', 'Saving is not available here.')
    const all = this.mine()
    if (!all.some((x) => x.id === id)) return fail('not_found', this.seed().some((d) => d.id === id) ? 'Programs set up for this machine cannot be removed here.' : 'No such program.')
    const r = this.runs.get(id)
    if (r && r.exitCode === undefined) return fail('running', 'Stop it before removing it.')
    this.runs.delete(id)
    try { writeFileSync(this.userFile, JSON.stringify({ apps: all.filter((x) => x.id !== id) }, null, 2), 'utf8') } catch (e) { return fail('save_failed', (e as Error).message) }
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
  ipc.handle(IPC.helpersList, (e) => guard(e, () => ({ ok: true, data: host.list() })))
  ipc.handle(IPC.helpersStart, (e, v: unknown) => guard(e, () => host.start(id(v))))
  ipc.handle(IPC.helpersStop, (e, v: unknown) => guard(e, () => host.stop(id(v))))
  ipc.handle(IPC.helpersLog, (e, v: unknown) => guard(e, () => host.log(id(v))))
  ipc.handle(IPC.helpersSave, (e, v: unknown) => guard(e, () => (v && typeof v === 'object' ? host.save(v as HelperInput) : fail('invalid', 'Nothing to save.'))))
  ipc.handle(IPC.helpersRemove, (e, v: unknown) => guard(e, () => host.remove(id(v))))
  ipc.handle(IPC.helpersPick, (e, v: unknown) => guard(e, async (): Promise<Envelope<string | null>> => ({ ok: true, data: pick ? await pick(v === 'folder' ? 'folder' : 'file') : null })))
}
