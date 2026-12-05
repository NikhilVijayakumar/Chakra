import { mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { HelperHost, readHelpers, registerHelpers } from './helpers'
import type { HelperDef } from './helpers'

const dir = mkdtempSync(join(tmpdir(), 'helpers-'))
const wait = async (cond: () => boolean, ms = 8000): Promise<void> => { const t = Date.now(); while (!cond() && Date.now() - t < ms) await new Promise((r) => setTimeout(r, 50)) }
const node = process.execPath
const server: HelperDef = { id: 'srv', name: 'Server', command: node, args: ['-e', "console.log('hello'); setInterval(() => {}, 1000)"], url: 'http://127.0.0.1:1/' }

describe('readHelpers', () => {
  const file = join(dir, 'helpers.json')
  it('keeps usable entries and skips the rest', () => {
    writeFileSync(file, JSON.stringify({ helpers: [server, { id: 'srv', name: 'dup', command: node }, { id: 'rel', name: 'Relative', command: 'run.bat' }, { id: 'bad id', name: 'x', command: node }, { id: 'ok2', name: 'Two', command: node, args: [1] }, { id: 'ok3', name: 'Three', command: node, url: 'file:///x' }] }))
    expect(readHelpers(file).map((h) => h.id)).toEqual(['srv'])
  })
  it('treats a missing or broken file as no helpers', () => {
    expect(readHelpers(join(dir, 'none.json'))).toEqual([])
    writeFileSync(file, '{ nope')
    expect(readHelpers(file)).toEqual([])
  })
})

describe('HelperHost', () => {
  it('starts, becomes ready when its url answers, logs, and stops the process', async () => {
    let up = false
    const host = new HelperHost(() => [server], async () => up)
    expect(host.list()[0].state).toBe('stopped')
    expect(host.start('srv').ok).toBe(true)
    expect(host.list()[0].state).toBe('starting')
    expect(host.list()[0].pid).toBeGreaterThan(0)
    up = true
    await wait(() => host.list()[0].state === 'running')
    expect(host.list()[0].state).toBe('running')
    await wait(() => host.log('srv').ok && (host.log('srv') as { data: string[] }).data.includes('hello'))
    expect((host.log('srv') as { data: string[] }).data).toContain('hello')
    expect(host.start('srv')).toMatchObject({ ok: false, error: { code: 'already_running' } })
    await host.stop('srv')
    expect(host.list()[0].state).toBe('exited')
  })
  it('refuses unknown ids and a missing program', () => {
    const host = new HelperHost(() => [{ id: 'gone', name: 'Gone', command: join(dir, 'missing.exe') }])
    expect(host.start('nope')).toMatchObject({ ok: false, error: { code: 'not_found' } })
    expect(host.start('gone')).toMatchObject({ ok: false, error: { code: 'not_installed' } })
    expect(host.log('nope')).toMatchObject({ ok: false })
  })
  it('stopAll ends what it started', async () => {
    const host = new HelperHost(() => [{ ...server, url: undefined }])
    host.start('srv')
    expect(host.list()[0].state).toBe('running')
    await host.stopAll()
    expect(host.list()[0].state).toBe('exited')
  })
})

describe('registerHelpers', () => {
  it('answers only the Chakra window, never an app', async () => {
    const handlers = new Map<string, (e: unknown, ...a: unknown[]) => unknown>()
    registerHelpers({ handle: (c, l) => { handlers.set(c, l) } }, new HelperHost(() => [server]), (sender) => sender === 'shell')
    expect(await handlers.get('chakra:helpers:list')!('app')).toMatchObject({ ok: false, error: { code: 'forbidden' } })
    expect(await handlers.get('chakra:helpers:start')!('app', 'srv')).toMatchObject({ ok: false, error: { code: 'forbidden' } })
    expect(await handlers.get('chakra:helpers:list')!('shell')).toMatchObject({ ok: true })
  })
})

describe('the owner’s own external apps', () => {
  const mk = () => { const file = join(mkdtempSync(join(tmpdir(), 'ext-')), 'external-apps.json'); return { file, host: new HelperHost(() => [server], async () => false, file) } }
  const input = { name: 'Comfy UI', command: node, args: '-e "console.log(1)" --x', url: 'http://127.0.0.1:8188/' }
  it('adds with a made id, keeps it across a restart, edits and removes', () => {
    const { file, host } = mk()
    const r = host.save(input)
    expect(r.ok && r.data.map((h) => [h.id, h.builtin])).toEqual([['srv', true], ['comfy-ui', false]])
    expect(readHelpers(file, 'apps')[0].args).toEqual(['-e', 'console.log(1)', '--x'])
    expect(new HelperHost(() => [server], undefined, file).list().map((h) => h.id)).toEqual(['srv', 'comfy-ui'])
    expect(host.save({ ...input, id: 'comfy-ui', name: 'Comfy' }).ok).toBe(true)
    expect(host.list()[1].name).toBe('Comfy')
    expect(host.save(input).ok && host.list().map((h) => h.id)).toEqual(['srv', 'comfy-ui', 'comfy-ui-2'])
    expect(host.remove('comfy-ui').ok).toBe(true)
  })
  it('refuses bad input, changing the machine’s own entries and removing a running one', async () => {
    const { host } = mk()
    expect(host.save({ ...input, name: ' ' })).toMatchObject({ ok: false, error: { code: 'invalid' } })
    expect(host.save({ ...input, command: 'run.bat' })).toMatchObject({ ok: false, error: { code: 'invalid' } })
    expect(host.save({ ...input, url: 'ftp://x' })).toMatchObject({ ok: false, error: { code: 'invalid' } })
    expect(host.save({ ...input, id: 'srv' })).toMatchObject({ ok: false, error: { code: 'not_found' } })
    expect(host.remove('srv')).toMatchObject({ ok: false, error: { code: 'not_found' } })
    host.save({ name: 'Live', command: node, args: '-e "setInterval(()=>{},1000)"' })
    host.start('live')
    expect(host.remove('live')).toMatchObject({ ok: false, error: { code: 'running' } })
    await host.stop('live')
    expect(host.remove('live').ok).toBe(true)
  })
})
