import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterAll, describe, expect, it } from 'vitest'
import { IPC, LONG_OPS } from '../shared/contract'
import { registerChakra } from './register'
import { closeConnection } from './connection'
import { installNodeLauncher, writeCli } from './testCli'

installNodeLauncher()

const setup = (extra: Partial<Parameters<typeof registerChakra>[0]> = {}) => {
  const dir = mkdtempSync(join(tmpdir(), 'chakra-reg-'))
  const cli = writeCli(dir, 'cli')
  const h: Record<string, (e: unknown, ...a: any[]) => any> = {}
  registerChakra({ appId: 'my-app', configDir: dir, ipc: { handle: (c, f) => { h[c] = f } }, ...extra })
  return { h, cli }
}

afterAll(() => closeConnection())

describe('registerChakra', () => {
  it('has no CLI configured until saved', async () => {
    const { h } = setup()
    expect((await h[IPC.call]({}, { op: 'sync.status' })).error.code).toBe('cli_unavailable')
  })
  it('reports connection status of the saved CLI', async () => {
    const { h, cli } = setup()
    expect((await h[IPC.cliStatus]({})).error.code).toBe('cli_unavailable')
    await h[IPC.cliSave]({}, cli)
    expect((await h[IPC.cliStatus]({})).ok).toBe(true)
  })
  it('saves only after main re-verifies, then proxies calls', async () => {
    const { h, cli } = setup()
    expect((await h[IPC.cliSave]({}, '/does/not/exist')).ok).toBe(false)
    expect((await h[IPC.cliGet]({})).cliPath).toBeNull()
    expect((await h[IPC.cliSave]({}, cli)).ok).toBe(true)
    expect((await h[IPC.cliGet]({})).cliPath).toBe(cli)
    const r = await h[IPC.call]({}, { op: 'auth.login', payload: { email: 'a', password: 'p' } })
    expect(r.data.argv).toEqual(['auth', 'login'])
  })
  it('injects appId for app-scoped ops and ignores one sent by the renderer', async () => {
    const { h, cli } = setup()
    await h[IPC.cliSave]({}, cli)
    const r = await h[IPC.call]({}, { op: 'content.get', payload: { appId: 'evil', content: 'holidays' } })
    expect(r.data.body).toEqual({ appId: 'my-app', content: 'holidays' })
    const login = await h[IPC.call]({}, { op: 'auth.login', payload: { email: 'a' } })
    expect(login.data.body.appId).toBe('my-app')
  })
  it('sets actorId from the signed-in session for project ops and refuses without one', async () => {
    const { h, cli } = setup({ actorId: (sender) => (sender as { who?: string })?.who ?? '' })
    await h[IPC.cliSave]({}, cli)
    const r = await h[IPC.call]({ sender: { who: 'e1' } }, { op: 'task.add', payload: { actorId: 'e9', projectId: 'PRJ001', record: {} } })
    expect(r.data.body).toMatchObject({ actorId: 'e1', appId: 'my-app', projectId: 'PRJ001' }) // a renderer-supplied actor is dropped
    expect(r.data.argv).toEqual(['task', 'add'])
    expect((await h[IPC.call]({ sender: {} }, { op: 'project.list', payload: { actorId: 'e1' } })).error.code).toBe('forbidden')
    expect((await h[IPC.call]({ sender: {} }, { op: 'google.status' })).data.body.actorId).toBeUndefined() // not a project op
  })
  it('rejects operations outside the whitelist (including meta.*)', async () => {
    const { h, cli } = setup()
    await h[IPC.cliSave]({}, cli)
    for (const op of ['meta.doctor', 'config.set', '../x', 5]) {
      expect((await h[IPC.call]({}, { op })).error.code).toBe('invalid_request')
    }
  })
  it('maps the write and quarantine operations to fixed CLI commands with the main-process appId', async () => {
    const { h, cli } = setup()
    await h[IPC.cliSave]({}, cli)
    const cases: [string, string[]][] = [
      ['content.create', ['content', 'create']], ['content.update', ['content', 'update']], ['content.delete', ['content', 'delete']],
      ['quarantine.list', ['quarantine', 'list']], ['quarantine.count', ['quarantine', 'count']], ['quarantine.reject', ['quarantine', 'reject']],
      ['quarantine.acceptSheets', ['quarantine', 'accept-sheets']], ['quarantine.applyLocal', ['quarantine', 'apply-local']],
      ['quarantine.fix', ['quarantine', 'fix']], ['quarantine.deleteRecord', ['quarantine', 'delete-record']], ['quarantine.scan', ['quarantine', 'scan']]
    ]
    for (const [op, argv] of cases) {
      const r = await h[IPC.call]({}, { op, payload: { appId: 'admin', content: 'departments', id: 'x' } })
      expect(r.data.argv).toEqual(argv)
      expect(r.data.body.appId).toBe('my-app')
    }
  })
  it('keeps passwords out of argv on writes', async () => {
    const { h, cli } = setup()
    await h[IPC.cliSave]({}, cli)
    const r = await h[IPC.call]({}, { op: 'content.create', payload: { content: 'employees', record: { password: 'hunter2' } } })
    expect(JSON.stringify(r.data.argv)).not.toContain('hunter2')
    expect(r.data.body.record.password).toBe('hunter2')
  })
  it('uses the long timeout only for sync, scan, attendance, project and sign-in operations', () => {
    expect([...LONG_OPS].sort()).toEqual(['attendance.initYear', 'attendance.sync', 'dhi.advise', 'dhi.review', 'dhi.sheetsPush', 'dhi.talk', 'dhi.tick', 'google.signin', 'insight.researchStart', 'project.create', 'project.prepare', 'project.sync', 'quarantine.scan', 'studio.harnessModels', 'studio.plotAudit', 'studio.projectStart', 'studio.sync', 'sync.run'])
  })
  it('falls back to the bundled CLI when the saved location is gone, and offers a file picker', async () => {
    const { h, cli } = setup({ chooseFile: async () => '/picked/chakra' })
    expect(await h[IPC.cliChoose]({})).toBe('/picked/chakra')
    await h[IPC.cliSave]({}, cli)
    const dir = mkdtempSync(join(tmpdir(), 'chakra-reg-'))
    const bundled = writeCli(dir, 'bundled')
    const other = setup({ configDir: dir, defaultCliPath: bundled })
    expect((await other.h[IPC.cliGet]({})).cliPath).toBe(bundled) // nothing saved: bundled
    await other.h[IPC.cliSave]({}, other.cli)
    expect((await other.h[IPC.cliGet]({})).cliPath).toBe(other.cli) // saved wins while it exists
    expect((await setup().h[IPC.cliChoose]({}))).toBeNull() // no picker wired: cancelled
  })
  it('broadcasts changed preferences to every window and can refuse the change to an app window', async () => {
    const sent: [string, unknown][] = []
    const { h, cli } = setup({ broadcast: (c, d) => { sent.push([c, d]) }, allow: (op, sender) => op !== 'prefs.set' || (sender as { id: number }).id === 1 })
    await h[IPC.cliSave]({}, cli)
    const denied = await h[IPC.call]({ sender: { id: 42 } }, { op: 'prefs.set', payload: { theme: 'dark' } })
    expect(denied.error.code).toBe('forbidden')
    expect(sent).toEqual([])
    expect((await h[IPC.call]({ sender: { id: 42 } }, { op: 'prefs.get' })).data.argv).toEqual(['prefs', 'get']) // reading is open to apps
    const ok = await h[IPC.call]({ sender: { id: 1 } }, { op: 'prefs.set', payload: { theme: 'dark' } })
    expect(ok.data.argv).toEqual(['prefs', 'set'])
    expect(ok.data.body.appId).toBeUndefined() // prefs are not app scoped
    expect(sent).toHaveLength(1)
    expect(sent[0][0]).toBe(IPC.prefsChanged)
  })
})
