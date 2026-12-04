import { spawn } from 'node:child_process'
import type { ChildProcess } from 'node:child_process'
import type { Envelope } from '../shared/contract'

const fail = (code: string, message: string): Envelope<never> => ({ ok: false, error: { code, message } })

/**
 * Runs inside the child: loads the app's module and answers `{id, channel, args}` messages with `{id, ok, data | error}`.
 * argv: module, export name, "1" when the module was written for Electron's main process. Then `require('electron')` is a
 * small shim (ipcMain.handle collects the handlers, dialog asks the host, app gives paths, a BrowserWindow can print a file to PDF or
 * draw it to PNG through the host) so such a module runs unchanged, and
 * a module's `init({ emit, ask })` may push events to the page and ask the host for a dialog.
 */
const RUNNER = `
const electron = process.argv[3] === '1';
const handlers = new Map();
const asks = new Map();
let nextAsk = 1;
const emit = (channel, data) => { try { process.send({ event: true, channel, data }); } catch (e) {} };
const ask = (kind, payload) => new Promise((res, rej) => { const aid = nextAsk++; asks.set(aid, { res, rej }); process.send({ ask: true, aid, kind, payload }); });
if (electron) {
  const Module = require('node:module');
  const path = require('node:path');
  const load = Module._load;
  const dataDir = process.env.CHAKRA_APP_DATA || process.cwd();
  const shim = {
    ipcMain: { handle: (c, f) => { handlers.set(c, f); }, on() {}, removeHandler: (c) => { handlers.delete(c); } },
    dialog: {
      showOpenDialog: (a, b) => ask('dialog.open', b || a),
      showSaveDialog: (a, b) => ask('dialog.save', b || a),
      showMessageBox: (a, b) => ask('dialog.message', b || a),
      showMessageBoxSync: () => 0
    },
    app: {
      isPackaged: false, setPath() {}, on() {}, quit() {}, whenReady: () => Promise.resolve(),
      getPath: (n) => (n === 'exe' ? process.execPath : n === 'appData' ? path.dirname(dataDir) : dataDir),
      getName: () => process.env.CHAKRA_APP_NAME || 'app',
      getVersion: () => process.env.CHAKRA_APP_VERSION || '0.0.0',
      getAppPath: () => path.dirname(process.argv[1])
    },
    BrowserWindow: class {
      constructor(o) {
        this.o = o || {}; this.file = null;
        this.webContents = {
          send: emit,
          printToPDF: async (options) => Buffer.from(await ask('window.pdf', { file: this.file, options }), 'base64'),
          capturePage: async (rect) => { const b64 = await ask('window.png', { file: this.file, width: this.o.width, height: this.o.height, rect }); return { toPNG: () => Buffer.from(b64, 'base64') }; }
        };
      }
      loadFile(f) { this.file = f; return Promise.resolve(); }
      destroy() {}
      static getAllWindows() { return []; }
    }
  };
  Module._load = function (request, ...rest) { return request === 'electron' ? shim : load.call(this, request, ...rest); };
}
const mod = require(process.argv[1]);
const fn = mod[process.argv[2]];
const dispatch = async (channel, args) => {
  const h = handlers.get(channel);
  if (h) return h({ sender: {} }, ...args);
  if (typeof fn === 'function') return fn(channel, ...args);
  throw new Error('unsupported channel ' + channel);
};
process.on('message', async (m) => {
  if (m.areply) { const w = asks.get(m.aid); asks.delete(m.aid); if (w) (m.ok ? w.res(m.data) : w.rej(new Error(m.message))); return; }
  try { process.send({ id: m.id, ok: true, data: await dispatch(m.channel, m.args) }); }
  catch (e) { process.send({ id: m.id, ok: false, message: String((e && e.message) || e) }); }
});
process.on('disconnect', async () => { try { if (typeof mod.dispose === 'function') await mod.dispose(); } catch (e) {} process.exit(0); });
(async () => {
  try {
    if (!electron && typeof fn !== 'function') throw new Error('the app module has no function ' + process.argv[2]);
    if (typeof mod.init === 'function') await mod.init({ emit, ask });
    process.send({ ready: true });
  } catch (e) { console.error(String((e && e.stack) || e)); process.exit(3); }
})();
`

/**
 * An app's own main-process logic, run in a separate Node process of its own (never in Chakra's main process): the
 * manifest's `main` module exports one function `(channel, ...args) => result`. Starts on first use, restarts after it exits,
 * and ends with the tab. The host sets the environment; the module cannot reach Chakra's windows or other apps.
 */
export interface AppMainHooks {
  /** The module runs as an Electron main-process module: `require('electron')` gives it the shim. */
  electron?: boolean
  /** An event the module pushed for its page. */
  onEvent?: (channel: string, data: unknown) => void
  /** The module asked the host to do something only the host can (a dialog); the answer goes back to the module. */
  onAsk?: (kind: string, payload: unknown) => Promise<unknown>
}

export class AppMain {
  private child: ChildProcess | null = null
  private starting: Promise<ChildProcess> | null = null
  private next = 1
  private readonly pending = new Map<number, (e: Envelope<unknown>) => void>()

  constructor(
    private readonly module: string,
    private readonly exportName: string,
    private readonly env: Record<string, string>,
    private readonly hooks: AppMainHooks = {},
    private readonly execPath: string = process.execPath
  ) {}

  private start(): Promise<ChildProcess> {
    if (this.child) return Promise.resolve(this.child)
    this.starting ??= new Promise<ChildProcess>((resolve, reject) => {
      const child = spawn(this.execPath, ['-e', RUNNER, this.module, this.exportName, this.hooks.electron ? '1' : '0'], {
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
      child.on('message', (m: { id?: number; ready?: boolean; ok?: boolean; data?: unknown; message?: string; event?: boolean; channel?: string; ask?: boolean; aid?: number; kind?: string; payload?: unknown }) => {
        if (m.ready) { this.child = child; resolve(child); return }
        if (m.event && typeof m.channel === 'string') { this.hooks.onEvent?.(m.channel, m.data); return }
        if (m.ask) {
          const reply = (r: { ok: boolean; data?: unknown; message?: string }): void => { child.send({ areply: true, aid: m.aid, ...r }, () => undefined) }
          if (!this.hooks.onAsk || typeof m.kind !== 'string') reply({ ok: false, message: 'not supported' })
          else this.hooks.onAsk(m.kind, m.payload).then((data) => reply({ ok: true, data }), (e: unknown) => reply({ ok: false, message: String((e as Error)?.message ?? e) }))
          return
        }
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
    if (child?.connected) {  // let the module stop what it started (terminals, runs): it exports dispose(); a stuck one is killed after two seconds
      await new Promise<void>((done) => {
        const timer = setTimeout(done, 2000)
        child.once('exit', () => { clearTimeout(timer); done() })
        child.disconnect()
      })
    }
    child?.removeAllListeners('exit')
    child?.kill()
    for (const done of this.pending.values()) done(fail('app_main_exited', 'The app was closed.'))
    this.pending.clear()
  }
}
