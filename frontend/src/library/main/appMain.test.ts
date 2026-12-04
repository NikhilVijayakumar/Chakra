import { mkdtempSync, writeFileSync } from 'node:fs'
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
