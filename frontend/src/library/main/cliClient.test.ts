import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterAll, describe, expect, it } from 'vitest'
import { validateCliPath, verifyCli } from './cliClient'
import { ChakraConnection, actionName, closeConnection } from './connection'
import { installNodeLauncher, writeCli } from './testCli'

installNodeLauncher()
const dir = mkdtempSync(join(tmpdir(), 'chakra-'))
afterAll(() => closeConnection())

describe('actionName', () => {
  it('normalizes hyphens to underscores', () => {
    expect(actionName('quarantine', 'accept-sheets')).toBe('quarantine.accept_sheets')
  })
})

describe('ChakraConnection', () => {
  it('serves many calls over one session; the payload is the request body, never argv', async () => {
    const c = new ChakraConnection(writeCli(dir, 'echo'))
    const a = await c.call('auth', 'login', { email: 'a@b.c', password: 'hunter2' })
    const b = await c.call('content', 'get', { content: 'holidays' })
    expect(a.ok && a.data).toEqual({ argv: ['auth', 'login'], body: { email: 'a@b.c', password: 'hunter2' } })
    expect(b.ok && (b.data as { argv: string[] }).argv).toEqual(['content', 'get'])
    await c.close()
  })
  it('passes Chakra domain codes through and maps framework codes', async () => {
    const body = `if(q.action==='a.domain')return err('invalid_credentials','Invalid credentials');if(q.action==='a.valid')return err('ACTION_VALIDATION_FAILED','Invalid action payload');ok(1)`
    const c = new ChakraConnection(writeCli(dir, 'errs', body))
    expect((await c.call('a', 'domain') as any).error).toEqual({ code: 'invalid_credentials', message: 'Invalid credentials' })
    expect((await c.call('a', 'valid') as any).error.code).toBe('invalid_request')
    await c.close()
  })
  it('maps spawn failure, timeout and a CLI that does not speak the protocol', async () => {
    expect((await new ChakraConnection(join(dir, 'missing'), { command: join(dir, 'missing'), args: [] }).call('a', 'b') as any).error.code).toBe('cli_unavailable')
    const hang = new ChakraConnection(writeCli(dir, 'hang', 'setTimeout(()=>{},5000)'))
    expect((await hang.call('a', 'b', {}, 150) as any).error.code).toBe('cli_timeout')
    await hang.close()
    const old = new ChakraConnection(writeCli(dir, 'old'), { command: process.execPath, args: ['-e', 'console.log("legacy")'] })
    expect((await old.call('a', 'b') as any).error.code).toBe('cli_unavailable')
  })
  it('restarts the session after the CLI exits', async () => {
    const c = new ChakraConnection(writeCli(dir, 'dies', `if(q.action==='a.die'){process.exit(1)}ok('alive')`))
    expect((await c.call('a', 'ping') as any).data).toBe('alive')
    expect((await c.call('a', 'die') as any).ok).toBe(false)
    expect((await c.call('a', 'ping') as any).data).toBe('alive')
    await c.close()
  })
})

describe('validateCliPath / verifyCli', () => {
  it('rejects missing files and directories', () => {
    expect(validateCliPath(join(dir, 'nope'))).toBeTruthy()
    expect(validateCliPath(dir)).toBeTruthy()
  })
  it('accepts a compatible CLI and reports doctor results', async () => {
    const p = writeCli(dir, 'good', `if(q.action==='meta.version')return ok({version:'1.2.3',apiVersion:4});ok({checks:[{id:'sqlite',ok:true,message:'x'},{id:'email',ok:false,message:'y'}]})`)
    const r = await verifyCli(p)
    expect(r.ok && r.data).toMatchObject({ version: '1.2.3', apiVersion: 4, healthy: false })
  })
  it('rejects an incompatible apiVersion', async () => {
    const p = writeCli(dir, 'old3', `ok({version:'0.2.0',apiVersion:2})`)
    expect((await verifyCli(p) as any).error.code).toBe('cli_incompatible')
  })
})
