import { contextBridge, ipcRenderer } from 'electron'
import { HOSTED_MAIN_FLAG, IPC } from '../shared/contract'
import type { ChakraApi } from '../shared/contract'

export const chakraApi: ChakraApi = {
  cli: {
    get: () => ipcRenderer.invoke(IPC.cliGet),
    verify: (p) => ipcRenderer.invoke(IPC.cliVerify, p),
    save: (p) => ipcRenderer.invoke(IPC.cliSave, p),
    status: () => ipcRenderer.invoke(IPC.cliStatus),
    choose: () => ipcRenderer.invoke(IPC.cliChoose)
  },
  call: (op, payload) => ipcRenderer.invoke(IPC.call, { op, payload }),
  app: {
    call: (group, command, payload) => ipcRenderer.invoke(IPC.appCall, { group, command, payload }),
    invoke: (channel, ...args) => ipcRenderer.invoke(IPC.appInvoke, { channel, args }),
    onEvent: (channel, cb) => hostedMainApi.receive(channel, cb as (d: unknown) => void),
    setContext: (context) => { void ipcRenderer.invoke(IPC.appContext, context) }
  },
  apps: {
    list: (userId) => ipcRenderer.invoke(IPC.appsList, userId),
    open: (appId, user) => ipcRenderer.invoke(IPC.appsOpen, appId, user)
  },
  suite: {
    members: () => ipcRenderer.invoke(IPC.suiteMembers),
    open: (id) => ipcRenderer.invoke(IPC.suiteOpen, id)
  },
  registry: {
    apps: () => ipcRenderer.invoke(IPC.registryApps),
    setCli: (slug, path) => ipcRenderer.invoke(IPC.registrySetCli, slug, path),
    dataGet: () => ipcRenderer.invoke(IPC.registryDataGet),
    dataSet: (path) => ipcRenderer.invoke(IPC.registryDataSet, path)
  },
  helpers: {
    list: () => ipcRenderer.invoke(IPC.helpersList),
    start: (id) => ipcRenderer.invoke(IPC.helpersStart, id),
    stop: (id) => ipcRenderer.invoke(IPC.helpersStop, id),
    log: (id) => ipcRenderer.invoke(IPC.helpersLog, id),
    save: (input) => ipcRenderer.invoke(IPC.helpersSave, input),
    remove: (id) => ipcRenderer.invoke(IPC.helpersRemove, id),
    pick: (kind) => ipcRenderer.invoke(IPC.helpersPick, kind)
  },
  tabs: {
    state: () => ipcRenderer.invoke(IPC.tabsState),
    activate: (id) => ipcRenderer.invoke(IPC.tabsActivate, id),
    close: (id) => ipcRenderer.invoke(IPC.tabsClose, id),
    closeAll: () => ipcRenderer.invoke(IPC.tabsCloseAll),
    home: (id) => ipcRenderer.invoke(IPC.tabsHome, id),
    onChange: (cb) => {
      const h = (_e: unknown, s: Parameters<typeof cb>[0]): void => cb(s)
      ipcRenderer.on(IPC.tabsChanged, h)
      return () => { ipcRenderer.removeListener(IPC.tabsChanged, h) }
    }
  },
  prefs: {
    get: () => ipcRenderer.invoke(IPC.call, { op: 'prefs.get' }),
    set: (patch) => ipcRenderer.invoke(IPC.call, { op: 'prefs.set', payload: patch }),
    onChange: (cb) => {
      const h = (_e: unknown, p: Parameters<typeof cb>[0]): void => cb(p)
      ipcRenderer.on(IPC.prefsChanged, h)
      return () => { ipcRenderer.removeListener(IPC.prefsChanged, h) }
    }
  },
  session: () => ipcRenderer.invoke(IPC.session)
}

/**
 * The transport shape astra's `IpcService` expects. `invoke(op, payload)` runs an allowlisted Chakra operation:
 * it resolves the data, or rejects with an Error whose message is safe to show and whose `code` is the CLI code.
 */
export const electronApi = {
  invoke: async (op: string, payload?: Record<string, unknown>): Promise<unknown> => {
    const r = (await ipcRenderer.invoke(IPC.call, { op, payload })) as { ok: boolean; data?: unknown; error?: { code: string; message: string } }
    if (r.ok) return r.data
    throw Object.assign(new Error(r.error?.message ?? 'Request failed'), { code: r.error?.code ?? 'internal' })
  },
  send: (): void => undefined,
  receive: (): (() => void) => () => undefined
}

/** `invoke(channel, ...args)` as the app's own preload offered it: the data, or a rejection carrying the host's message. */
export const hostedMainApi = {
  invoke: async (channel: string, ...args: unknown[]): Promise<unknown> => {
    const r = (await ipcRenderer.invoke(IPC.appInvoke, { channel, args })) as { ok: boolean; data?: unknown; error?: { code: string; message: string } }
    if (r.ok) return r.data
    throw Object.assign(new Error(r.error?.message ?? 'Request failed'), { code: r.error?.code ?? 'internal' })
  },
  send: (): void => undefined,
  /** Events the app's module pushed (job updates, terminal output) for this page. */
  receive: (channel: string, callback: (data: unknown) => void): (() => void) => {
    const h = (_e: unknown, m: { channel: string; data: unknown }): void => { if (m.channel === channel) callback(m.data) }
    ipcRenderer.on(IPC.appEvent, h)
    return () => { ipcRenderer.removeListener(IPC.appEvent, h) }
  },
  /** The same under the name some apps' preloads used. */
  on: (channel: string, callback: (data: unknown) => void): (() => void) => hostedMainApi.receive(channel, callback)
}

/** Call from the app's preload script. Exposes `window.chakra` and the astra-compatible `window.electronAPI`. */
export const exposeChakra = (): void => {
  contextBridge.exposeInMainWorld('chakra', chakraApi)
  // An app with its own main module keeps the transport it was written for: electronAPI.invoke(channel, ...args) -> that module.
  contextBridge.exposeInMainWorld('electronAPI', process.argv.includes(HOSTED_MAIN_FLAG) ? hostedMainApi : electronApi)
}
