import { existsSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { HelperHost, importExternalApps, readHelpers, registerHelpers } from './helpers'
import type { ExternalStore, HelperDef } from './helpers'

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
  /** Stands in for Chakra's registry: keeps rows, makes ids, refuses an empty name. */
  const fakeStore = (): ExternalStore => {
    let rows: HelperDef[] = []
    return {
      list: async () => rows,
      save: async (i) => {
        if (!i.name.trim()) return { ok: false, error: { code: 'validation_failed', message: 'name' } }
        const id = i.id ?? i.name.toLowerCase().replace(/[^a-z0-9]+/g, '-')
        const def: HelperDef = { id, name: i.name, command: i.command, args: i.args }
        rows = i.id ? rows.map((r) => (r.id === id ? def : r)) : [...rows, def]
        return { ok: true, data: rows }
      },
      remove: async (id) => { rows = rows.filter((r) => r.id !== id); return { ok: true, data: rows } }
    }
  }
  const input = { name: 'Comfy UI', command: node, args: '-e "console.log(1)" --x' }
  it('saves through the store, splits the arguments, and lists seed first with the machine’s own marked builtin', async () => {
    const store = fakeStore()
    const host = new HelperHost(() => [server], async () => false, store)
    const r = await host.save(input)
    expect(r.ok && r.data.map((h) => [h.id, h.builtin])).toEqual([['srv', true], ['comfy-ui', false]])
    expect((await store.list())[0].args).toEqual(['-e', 'console.log(1)', '--x'])
    const again = new HelperHost(() => [server], undefined, store)   // a new window reads the same registry
    await again.reload()
    expect(again.list().map((h) => h.id)).toEqual(['srv', 'comfy-ui'])
    expect((await host.save({ ...input, id: 'comfy-ui', name: 'Comfy' })).ok).toBe(true)
    expect(host.list()[1].name).toBe('Comfy')
    expect((await host.remove('comfy-ui')).ok).toBe(true)
    expect(host.list().map((h) => h.id)).toEqual(['srv'])
  })
  it('passes the registry’s refusals on, and refuses changing the machine’s own entries or a running one', async () => {
    const host = new HelperHost(() => [server], async () => false, fakeStore())
    expect(await host.save({ ...input, name: ' ' })).toMatchObject({ ok: false, error: { code: 'validation_failed' } })
    expect(await host.save({ ...input, id: 'srv' })).toMatchObject({ ok: false, error: { code: 'not_found' } })
    expect(await host.remove('srv')).toMatchObject({ ok: false, error: { code: 'not_found' } })
    await host.save({ name: 'Live', command: node, args: '-e "setInterval(()=>{},1000)"' })
    host.start('live')
    expect(await host.remove('live')).toMatchObject({ ok: false, error: { code: 'running' } })
    expect(await host.save({ id: 'live', name: 'Live', command: node })).toMatchObject({ ok: false, error: { code: 'running' } })
    await host.stop('live')
    expect((await host.remove('live')).ok).toBe(true)
  })
})

describe('importExternalApps', () => {
  it('moves the old file into an empty registry once and sets the file aside', async () => {
    const file = join(mkdtempSync(join(tmpdir(), 'imp-')), 'external-apps.json')
    writeFileSync(file, JSON.stringify({ apps: [{ id: 'a', name: 'A', command: node, args: ['-x'] }, { id: 'b', name: 'B', command: 'rel.bat' }] }))
    const saved: string[] = []
    const store: ExternalStore = { list: async () => [], save: async (i) => { saved.push(i.name); return { ok: true, data: [] } }, remove: async () => ({ ok: true, data: [] }) }
    expect(await importExternalApps(store, file)).toBe(1)   // the unusable entry is skipped
    expect(saved).toEqual(['A'])
    expect(existsSync(file)).toBe(false)
    expect(existsSync(`${file}.imported`)).toBe(true)
    expect(await importExternalApps(store, file)).toBe(0)
  })
  it('leaves the file when the registry already has programs', async () => {
    const file = join(mkdtempSync(join(tmpdir(), 'imp-')), 'external-apps.json')
    writeFileSync(file, JSON.stringify({ apps: [{ id: 'a', name: 'A', command: node }] }))
    const store: ExternalStore = { list: async () => [{ id: 'x', name: 'X', command: node }], save: async () => ({ ok: true, data: [] }), remove: async () => ({ ok: true, data: [] }) }
    expect(await importExternalApps(store, file)).toBe(0)
    expect(existsSync(file)).toBe(true)
  })
})
