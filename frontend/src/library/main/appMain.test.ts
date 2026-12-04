import { existsSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { AppMain } from './appMain'

const dir = mkdtempSync(join(tmpdir(), 'chakra-main-'))
const mod = join(dir, 'app-main.cjs')
writeFileSync(
  mod,
  `exports.invoke = async (channel, ...args) => {
  if (channel === 'boom') throw new Error('nope');
  if (channel === 'buf') return Buffer.from([1, 2, 3]);
  if (channel === 'die') process.exit(1);
  if (channel === 'slow') await new Promise((r) => setTimeout(r, 5000));
  return { channel, args, actor: process.env.CHAKRA_ACTOR, pid: process.pid };
};
exports.other = async () => 'other';`
)
const alive = (pid: number): boolean => { try { process.kill(pid, 0); return true } catch { return false } }
const make = (exportName = 'invoke') => new AppMain(mod, exportName, { CHAKRA_ACTOR: 'EMP7' })

describe('AppMain', () => {
  it('runs the app module in a separate process with the host environment', async () => {
    const m = make()
    const r = await m.invoke('hello', [1, { a: 2 }])
    expect(r).toMatchObject({ ok: true, data: { channel: 'hello', args: [1, { a: 2 }], actor: 'EMP7' } })
    expect((r as { data: { pid: number } }).data.pid).not.toBe(process.pid)
    await m.close()
  })
  it('keeps one process across calls, passes buffers, reports a throw as app_error and a bad export as unavailable', async () => {
    const m = make()
    const a = (await m.invoke('x', [])) as { data: { pid: number } }
    const b = (await m.invoke('y', [])) as { data: { pid: number } }
    expect(a.data.pid).toBe(b.data.pid)
    const buf = (await m.invoke('buf', [])) as { data: Uint8Array }
    expect(Array.from(buf.data)).toEqual([1, 2, 3])
    expect(await m.invoke('boom', [])).toEqual({ ok: false, error: { code: 'app_error', message: 'nope' } })
    await m.close()
    expect(await make('missing').invoke('x', [])).toMatchObject({ ok: false, error: { code: 'app_main_unavailable' } })
  })
  it('restarts after the process dies and fails the call that was running', async () => {
    const m = make()
    const first = (await m.invoke('x', [])) as { data: { pid: number } }
    expect(await m.invoke('die', [])).toMatchObject({ ok: false, error: { code: 'app_main_exited' } })
    const again = (await m.invoke('x', [])) as { data: { pid: number } }
    expect(again.data.pid).not.toBe(first.data.pid)
    await m.close()
  })
  it('times out a call that is too slow', async () => {
    const m = make()
    expect(await m.invoke('slow', [], 200)).toMatchObject({ ok: false, error: { code: 'app_main_timeout' } })
    await m.close()
  })
  it('leaves no process behind after close', async () => {
    const m = make()
    const { pid } = ((await m.invoke('x', [])) as { data: { pid: number } }).data
    expect(alive(pid)).toBe(true)
    await m.close()
    await new Promise((r) => setTimeout(r, 500))
    expect(alive(pid)).toBe(false)
  })
})

describe('AppMain with an Electron-style module', () => {
  const emod = join(dir, 'electron-main.cjs')
  writeFileSync(
    emod,
    `const { ipcMain, dialog, app } = require('electron');
let emit;
exports.init = async (host) => { emit = host.emit; };
ipcMain.handle('echo', async (_e, ...a) => ({ a, data: app.getPath('userData'), version: app.getVersion(), packaged: app.isPackaged }));
ipcMain.handle('pick', async () => { const r = await dialog.showOpenDialog({ title: 'Pick', properties: ['openFile'] }); return r; });
ipcMain.handle('tick', async (_e, n) => { emit('run:event', { n }); return 'sent'; });
ipcMain.handle('boom', async () => { throw new Error('bad'); });
ipcMain.handle('pdf', async () => { const { BrowserWindow } = require('electron'); const w = new BrowserWindow({ show: false }); await w.loadFile('C:/book.html'); const b = await w.webContents.printToPDF({ printBackground: true }); w.destroy(); return Array.from(b); });
ipcMain.handle('png', async () => { const { BrowserWindow } = require('electron'); const w = new BrowserWindow({ width: 40, height: 20 }); await w.loadFile('C:/page.html'); const i = await w.webContents.capturePage({ x: 0, y: 0, width: 40, height: 20 }); return Array.from(i.toPNG()); });`
  )
  const make2 = (hooks: ConstructorParameters<typeof AppMain>[3] = {}) =>
    new AppMain(emod, 'invoke', { CHAKRA_APP_DATA: join(dir, 'appdata'), CHAKRA_APP_VERSION: '1.2.3' }, { electron: true, ...hooks })

  it('collects ipcMain handlers, gives app paths and reports a throw', async () => {
    const m = make2()
    expect(await m.invoke('echo', [1, 'x'])).toEqual({ ok: true, data: { a: [1, 'x'], data: join(dir, 'appdata'), version: '1.2.3', packaged: false } })
    expect(await m.invoke('boom', [])).toEqual({ ok: false, error: { code: 'app_error', message: 'bad' } })
    expect(await m.invoke('nope', [])).toMatchObject({ ok: false, error: { code: 'app_error', message: 'unsupported channel nope' } })
    await m.close()
  })
  it('sends events to the host and answers dialog requests through it', async () => {
    const events: unknown[] = []
    const asked: unknown[] = []
    const m = make2({ onEvent: (c, d) => events.push([c, d]), onAsk: async (k, p) => { asked.push([k, p]); return { canceled: false, filePaths: ['C:/x.zip'] } } })
    expect(await m.invoke('tick', [7])).toEqual({ ok: true, data: 'sent' })
    expect(events).toEqual([['run:event', { n: 7 }]])
    expect(await m.invoke('pick', [])).toEqual({ ok: true, data: { canceled: false, filePaths: ['C:/x.zip'] } })
    expect(asked).toEqual([['dialog.open', { title: 'Pick', properties: ['openFile'] }]])
    await m.close()
  })
  it('prints and draws a file through the host, with the window size and the options it was given', async () => {
    const asked: [string, any][] = []
    const m = make2({ onAsk: async (k, p) => { asked.push([k, p]); return Buffer.from([7, 8, 9]).toString('base64') } })
    expect(await m.invoke('pdf', [])).toEqual({ ok: true, data: [7, 8, 9] })
    expect(await m.invoke('png', [])).toEqual({ ok: true, data: [7, 8, 9] })
    expect(asked).toEqual([
      ['window.pdf', { file: 'C:/book.html', options: { printBackground: true } }],
      ['window.png', { file: 'C:/page.html', width: 40, height: 20, rect: { x: 0, y: 0, width: 40, height: 20 } }]
    ])
    await m.close()
  })
  it('refuses a dialog when the host does not offer one', async () => {
    const m = make2()
    expect(await m.invoke('pick', [])).toMatchObject({ ok: false, error: { code: 'app_error', message: 'not supported' } })
    await m.close()
  })
})

describe('AppMain dispose', () => {
  it('lets the module clean up before the process ends', async () => {
    const marker = join(dir, 'disposed.txt')
    const dm = join(dir, 'dispose-main.cjs')
    writeFileSync(dm, `exports.invoke = async () => 1; exports.dispose = async () => { require('node:fs').writeFileSync(${JSON.stringify(marker)}, 'bye'); };`)
    const m = new AppMain(dm, 'invoke', {})
    await m.invoke('x', [])
    await m.close()
    expect(existsSync(marker)).toBe(true)
  })
})
