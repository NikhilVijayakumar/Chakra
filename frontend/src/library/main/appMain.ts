import { spawn } from 'node:child_process'
import type { ChildProcess } from 'node:child_process'
import type { Envelope } from '../shared/contract'

const fail = (code: string, message: string): Envelope<never> => ({ ok: false, error: { code, message } })

/** Runs inside the child: loads the app's module and answers `{id, channel, args}` messages with `{id, ok, data | error}`. */
const RUNNER = `
const mod = require(process.argv[1]);
const fn = mod[process.argv[2]];
process.on('message', async (m) => {
  try { process.send({ id: m.id, ok: true, data: await fn(m.channel, ...m.args) }); }
  catch (e) { process.send({ id: m.id, ok: false, message: String((e && e.message) || e) }); }
});
process.on('disconnect', () => process.exit(0));
if (typeof fn !== 'function') { console.error('the app module has no function ' + process.argv[2]); process.exit(3); }
process.send({ ready: true });
`

/**
 * An app's own main-process logic, run in a separate Node process of its own (never in Chakra's main process): the
 * manifest's `main` module exports one function `(channel, ...args) => result`. Starts on first use, restarts after it exits,
 * and ends with the tab. The host sets the environment; the module cannot reach Chakra's windows or other apps.
 */
export class AppMain {
  private child: ChildProcess | null = null
  private starting: Promise<ChildProcess> | null = null
  private next = 1
  private readonly pending = new Map<number, (e: Envelope<unknown>) => void>()

  constructor(
    private readonly module: string,
    private readonly exportName: string,
    private readonly env: Record<string, string>,
    private readonly execPath: string = process.execPath
  ) {}

  private start(): Promise<ChildProcess> {
    if (this.child) return Promise.resolve(this.child)
    this.starting ??= new Promise<ChildProcess>((resolve, reject) => {
      const child = spawn(this.execPath, ['-e', RUNNER, this.module, this.exportName], {
        env: { ...process.env, ...this.env, ELECTRON_RUN_AS_NODE: '1' },
        stdio: ['ignore', 'ignore', 'ignore', 'ipc'],
        serialization: 'advanced', // buffers (audio) cross the channel intact
        windowsHide: true
      })
      const gone = (): void => {
        if (this.child === child) this.child = null
        for (const done of this.pending.values()) done(fail('app_main_exited', 'The app stopped. Try again.'))
        this.pending.clear()
        reject(new Error('exited before ready'))
      }
      child.once('exit', gone)
      child.once('error', gone)
      child.on('message', (m: { id?: number; ready?: boolean; ok?: boolean; data?: unknown; message?: string }) => {
        if (m.ready) { this.child = child; resolve(child); return }
        const done = m.id === undefined ? undefined : this.pending.get(m.id)
        if (!done || m.id === undefined) return
        this.pending.delete(m.id)
        done(m.ok ? { ok: true, data: m.data } : fail('app_error', m.message ?? 'The app failed.'))
      })
    }).finally(() => { this.starting = null })
    return this.starting
  }

  async invoke(channel: string, args: unknown[], timeoutMs = 20 * 60_000): Promise<Envelope<unknown>> {
    let child: ChildProcess
    try { child = await this.start() } catch { return fail('app_main_unavailable', 'The app could not start.') }
    const id = this.next++
    return new Promise((resolve) => {
      const timer = setTimeout(() => { this.pending.delete(id); resolve(fail('app_main_timeout', 'The app did not answer in time.')) }, timeoutMs)
      this.pending.set(id, (e) => { clearTimeout(timer); resolve(e) })
      child.send({ id, channel, args }, (err) => { if (err) { this.pending.delete(id); clearTimeout(timer); resolve(fail('app_main_unavailable', 'The app could not be reached.')) } })
    })
  }

  async close(): Promise<void> {
    const child = this.child ?? (await this.starting?.catch(() => null)) ?? null
    this.child = null
    child?.removeAllListeners('exit')
    child?.kill()
    for (const done of this.pending.values()) done(fail('app_main_exited', 'The app was closed.'))
    this.pending.clear()
  }
}
