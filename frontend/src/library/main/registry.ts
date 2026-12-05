import { IPC } from '../shared/contract'
import type { AppSetting, DataLocation, Envelope } from '../shared/contract'
import { runCli } from './cliClient'
import type { ExternalStore, HelperDef } from './helpers'
import type { IpcLike } from './register'

const fail = (code: string, message: string): Envelope<never> => ({ ok: false, error: { code, message } })

interface ExternalRow { id: string; name: string; description: string; command: string; args: string[]; cwd: string; url: string }
const toDef = (r: ExternalRow): HelperDef => ({ id: r.id, name: r.name, ...(r.description ? { description: r.description } : {}), command: r.command, ...(r.args.length ? { args: r.args } : {}), ...(r.cwd ? { cwd: r.cwd } : {}), ...(r.url ? { url: r.url } : {}) })

/** Chakra's registry in the CLI's database: the apps and the CLI each runs, the one data folder, and the external programs. Not cache: clearing the cache leaves it. */
export interface RegistryClient {
  apps(): Promise<Envelope<AppSetting[]>>
  register(apps: { slug: string; name: string; version: string; bundledCli: string }[]): Promise<Envelope<AppSetting[]>>
  setCli(slug: string, cliPath: string): Promise<Envelope<AppSetting[]>>
  dataGet(): Promise<Envelope<DataLocation>>
  dataSet(path: string): Promise<Envelope<DataLocation>>
  external: ExternalStore
}

export const createRegistryClient = (cliPath: () => Promise<string | null>): RegistryClient => {
  const call = async <T>(command: string, payload: Record<string, unknown> = {}): Promise<Envelope<T>> => {
    const cli = await cliPath()
    if (!cli) return fail('cli_unavailable', 'CLI location is not configured')
    return (await runCli(cli, 'registry', command, payload)) as Envelope<T>
  }
  const defs = (r: Envelope<ExternalRow[]>): Envelope<HelperDef[]> => (r.ok ? { ok: true, data: r.data.map(toDef) } : r)
  return {
    apps: () => call('app-list'),
    register: (apps) => call('app-register', { apps }),
    setCli: (slug, path) => call('app-set-cli', { slug, cliPath: path }),
    dataGet: () => call('data-get'),
    dataSet: (path) => call('data-set', { path }),
    external: {
      list: async () => { const r = defs(await call<ExternalRow[]>('external-list')); if (!r.ok) throw new Error(r.error.message); return r.data },
      save: async (i) => defs(await call<ExternalRow[]>('external-save', { ...i })),
      remove: async (id) => defs(await call<ExternalRow[]>('external-remove', { id }))
    }
  }
}

/** Shell-only IPC for the app settings and the data location. A hosted page is refused by `allow`. */
export const registerRegistry = (ipc: IpcLike, client: RegistryClient, allow: (sender: unknown) => boolean): void => {
  const guard = <T>(e: unknown, run: () => Promise<Envelope<T>>): Promise<Envelope<T>> | Envelope<never> => (allow(e) ? run() : fail('forbidden', 'Only the Chakra window can do this.'))
  const text = (v: unknown): string => (typeof v === 'string' ? v : '')
  ipc.handle(IPC.registryApps, (e) => guard(e, () => client.apps()))
  ipc.handle(IPC.registrySetCli, (e, slug: unknown, path: unknown) => guard(e, () => client.setCli(text(slug), text(path))))
  ipc.handle(IPC.registryDataGet, (e) => guard(e, () => client.dataGet()))
  ipc.handle(IPC.registryDataSet, (e, path: unknown) => guard(e, () => client.dataSet(text(path))))
}
