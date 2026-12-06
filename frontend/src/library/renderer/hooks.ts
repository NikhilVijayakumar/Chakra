import { useCallback, useEffect, useRef, useState } from 'react'
import type { Envelope, AppSetting, DataLocation, HelperInfo, HelperInput, TabsState, LaunchableApp, AttendanceCell, AttendanceSyncResult, Op, QuarantineEntry, Row, SyncResult, SyncStatus, User, VerifyResult } from '../shared/contract'
import { StateType, useDataState } from '@nikhilvijayakumar/astra'
import type { ServerResponse } from '@nikhilvijayakumar/astra'
import { call, callServer, getApi, toServerResponse } from './api'
import { messageFor } from './strings'
import type { Strings } from './strings'

// Headless logic behind the default screens. Apps build their own screens on these.

export type ConnectionState = 'checking' | 'connected' | 'unhealthy' | 'disconnected'

/** Is the CLI configured, reachable, compatible and healthy? Optionally re-checks every `pollMs`. */
export const useCliConnection = (pollMs = 0) => {
  const [state, setState] = useState<ConnectionState>('checking')
  const [result, setResult] = useState<VerifyResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const recheck = useCallback(async () => {
    const r = await getApi().cli.status()
    if (r.ok) { setResult(r.data); setError(null); setState(r.data.healthy ? 'connected' : 'unhealthy') }
    else { setResult(null); setError(messageFor(r.error.code)); setState('disconnected') }
    return r
  }, [])
  useEffect(() => {
    void recheck()
    if (!pollMs) return
    const t = setInterval(() => void recheck(), pollMs)
    return () => clearInterval(t)
  }, [recheck, pollMs])
  return { state, result, error, recheck }
}

export const useCliConfig = (onSaved?: () => void) => {
  const [path, setPath] = useState('')
  const [result, setResult] = useState<VerifyResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [verifiedPath, setVerifiedPath] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  useEffect(() => { void getApi().cli.get().then((c) => c.cliPath && setPath(c.cliPath)) }, [])
  const verify = async (): Promise<void> => {
    setError(null); setResult(null); setSaved(false)
    const r = await getApi().cli.verify(path.trim())
    if (r.ok) { setResult(r.data); setVerifiedPath(path.trim()) } else { setError(messageFor(r.error.code)); setVerifiedPath(null) }
  }
  const choose = async (): Promise<void> => {
    const p = await getApi().cli.choose()
    if (!p) return
    setPath(p)
    setError(null); setResult(null); setSaved(false)
    const r = await getApi().cli.verify(p) // a picked file is checked straight away
    if (r.ok) { setResult(r.data); setVerifiedPath(p) } else { setError(messageFor(r.error.code)); setVerifiedPath(null) }
  }
  const save = async (): Promise<void> => {
    const r = await getApi().cli.save(path.trim())
    if (r.ok) { setSaved(true); onSaved?.() } else setError(messageFor(r.error.code))
  }
  return { path, setPath, result, error, saved, canSave: !!result && verifiedPath === path.trim(), verify, choose, save }
}

const MAX_ATTEMPTS = 3
const LOCK_SECONDS = 30

/** Login with a UX-only lockout after 3 bad attempts; the CLI stays the authority. */
export const useLogin = (onLogin: (u: User) => void, strings: Strings) => {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [accessDenied, setAccessDenied] = useState(false)
  const [attempts, setAttempts] = useState(0)
  const [lock, setLock] = useState(0)
  const timer = useRef<ReturnType<typeof setInterval> | undefined>(undefined)
  useEffect(() => () => clearInterval(timer.current), [])
  useEffect(() => { if (lock <= 0) clearInterval(timer.current) }, [lock])
  const submit = async (): Promise<void> => {
    if (lock > 0 || !email || !password) return
    setBusy(true); setError(null)
    const r = await call<{ user: User }>('auth.login', { email, password })
    setBusy(false); setPassword('')
    if (r.ok) return onLogin(r.data.user)
    if (r.error.code === 'app_access_denied') { setAccessDenied(true); return }
    const n = attempts + 1
    if (r.error.code === 'invalid_credentials' && n >= MAX_ATTEMPTS) {
      setAttempts(0); setLock(LOCK_SECONDS)
      timer.current = setInterval(() => setLock((s) => s - 1), 1000)
    } else setAttempts(n)
    setError(r.error.code === 'invalid_credentials' ? strings.invalidCredentials : messageFor(r.error.code))
  }
  return { email, setEmail, password, setPassword, busy, error, accessDenied, clearAccessDenied: () => setAccessDenied(false), lockSeconds: lock, submit }
}

export type ForgotStep = 'email' | 'otp' | 'password' | 'done'

/** email -> OTP -> new password. The reset token stays inside this hook. */
export const useForgotPassword = () => {
  const [step, setStep] = useState<ForgotStep>('email')
  const [email, setEmail] = useState('')
  const [otp, setOtp] = useState('')
  const [token, setToken] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const act = async (fn: () => Promise<string | null>): Promise<void> => {
    setBusy(true); setError(null)
    const code = await fn()
    setBusy(false)
    if (code) setError(messageFor(code))
  }
  const sendOtp = (): Promise<void> => act(async () => {
    const r = await call('auth.otpSend', { email })
    if (r.ok) setStep('otp')
    return r.ok ? null : r.error.code
  })
  const verifyOtp = (): Promise<void> => act(async () => {
    const r = await call<{ resetToken: string }>('auth.otpVerify', { email, otp })
    if (r.ok) { setToken(r.data.resetToken); setStep('password') }
    return r.ok ? null : r.error.code
  })
  const reset = (): Promise<void> => act(async () => {
    const r = await call('auth.resetPassword', { email, resetToken: token, newPassword: password })
    setPassword(''); setToken('')
    if (r.ok) setStep('done')
    else if (r.error.code === 'reset_token_invalid') setStep('email')
    return r.ok ? null : r.error.code
  })
  return { step, email, setEmail, otp, setOtp, password, setPassword, busy, error, sendOtp, verifyOtp, reset }
}

export const useSync = (onChange?: (s: SyncStatus | null) => void) => {
  const [status, setStatus] = useState<SyncStatus | null>(null)
  const [last, setLast] = useState<SyncResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const refresh = useCallback(async () => {
    const r = await call<SyncStatus>('sync.status')
    setStatus(r.ok ? r.data : null)
    setError(r.ok ? null : messageFor(r.error.code))
    onChange?.(r.ok ? r.data : null)
  }, [onChange])
  useEffect(() => { void refresh() }, [refresh])
  const run = async (): Promise<void> => {
    setBusy(true)
    const r = await call<SyncResult>('sync.run', { target: 'all' })
    setBusy(false)
    if (r.ok) setLast(r.data); else setError(messageFor(r.error.code))
    await refresh()
  }
  /** Forget the local copy and rebuild it from the sheet. Unpushed local edits are lost. */
  const clearCache = async (): Promise<void> => {
    setBusy(true)
    const r = await call<{ cleared: true }>('sync.clear')
    if (!r.ok) { setBusy(false); setError(messageFor(r.error.code)); return }
    await run()
  }
  return { status, last, busy, error, refresh, run, clearCache }
}

/** Validation errors name the field and never a secret (CLI contract), so they are shown as-is; others are mapped. */
const errText = (e: { code: string; message: string }): string => (e.code === 'validation_failed' ? e.message : messageFor(e.code))

/** astra's `load` is a new function every render; hold the latest in a ref so effects depend only on real inputs. */
const useStableLoad = <T,>(load: (c: () => Promise<ServerResponse<T>>) => Promise<void>) => {
  const ref = useRef(load)
  useEffect(() => { ref.current = load })
  return useCallback((c: () => Promise<ServerResponse<T>>) => ref.current(c), [])
}

/** Live rows of one content (state handled by astra's `useDataState`). `reload` after changes made elsewhere. */
export const useContent = (content: string, where?: Record<string, string>) => {
  const [state, rawLoad] = useDataState<Row[]>()
  const load = useStableLoad(rawLoad)
  const key = JSON.stringify(where ?? null)
  const reload = useCallback(
    () => load(() => callServer<{ rows: Row[] }, Row[]>('content.get', { content, where: key === 'null' ? undefined : JSON.parse(key) }, (d) => d.rows)),
    [load, content, key]
  )
  useEffect(() => { void reload() }, [reload])
  return { rows: state.data ?? [], loading: state.state !== StateType.COMPLETED, error: state.isError ? state.statusMessage : null, reload }
}

export interface MutationResult { ok: boolean; error: string | null; row?: Row }

/** Create, update and delete for one content. Edits stay local until the next sync pushes them. */
export const useContentMutations = (content: string, onChange?: () => void) => {
  const [busy, setBusy] = useState(false)
  const run = async (op: 'content.create' | 'content.update' | 'content.delete', payload: Record<string, unknown>): Promise<MutationResult> => {
    setBusy(true)
    const r = await call<{ row?: Row }>(op, { content, ...payload })
    setBusy(false)
    if (!r.ok) return { ok: false, error: errText(r.error) }
    onChange?.()
    return { ok: true, error: null, row: r.data.row }
  }
  return {
    busy,
    create: (record: Row) => run('content.create', { record }),
    // contents with a composite key (app_employees, app_teams) are addressed by a key object, others by id
    update: (id: string | Row, record: Partial<Row>) => run('content.update', typeof id === 'string' ? { id, record } : { key: id, record }),
    remove: (id: string | Row) => run('content.delete', typeof id === 'string' ? { id } : { key: id })
  }
}

/** Attendance cells for one year (optionally one month), with set and sync. Edits stay local until `sync`. */
export const useAttendance = (year: number, month?: number) => {
  const [state, rawLoad] = useDataState<{ cells: AttendanceCell[]; dirty: number }>()
  const load = useStableLoad(rawLoad)
  const [actionError, setActionError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const reload = useCallback(() => load(() => callServer('attendance.get', { year, month })), [load, year, month])
  useEffect(() => { void reload() }, [reload])
  const act = async <T,>(op: Op, payload: Record<string, unknown>): Promise<{ ok: boolean; error: string | null; data?: T }> => {
    setBusy(true)
    const r = await call<T>(op, payload)
    setBusy(false)
    if (!r.ok) { const e = errText(r.error); setActionError(e); return { ok: false, error: e } }
    setActionError(null)
    await reload()
    return { ok: true, error: null, data: r.data }
  }
  return {
    cells: state.data?.cells ?? [], dirty: state.data?.dirty ?? 0, busy, reload,
    error: actionError ?? (state.isError ? state.statusMessage : null),
    set: (employeeId: string, date: string, key: string) => act('attendance.set', { employeeId, date, key }),
    sync: () => act<AttendanceSyncResult>('attendance.sync', { year }),
    initYear: (spreadsheetId?: string) => act<{ year: number; created: string[] }>('attendance.initYear', { year, spreadsheetId })
  }
}

/** Installed apps this user may open, and `open` to start one in its own window (state by astra's `useDataState`). */
export const useLaunchableApps = (user: User) => {
  const [state, rawLoad] = useDataState<LaunchableApp[]>()
  const load = useStableLoad(rawLoad)
  const [openError, setOpenError] = useState<string | null>(null)
  const reload = useCallback(
    async () => load(async () => toServerResponse(await getApi().apps.list(user.id))),
    [load, user.id]
  )
  useEffect(() => { void reload() }, [reload])
  const open = async (appId: string): Promise<boolean> => {
    const r = await getApi().apps.open(appId, user)
    setOpenError(r.ok ? null : messageFor(r.error.code))
    return r.ok
  }
  return {
    apps: state.data ?? [], loading: state.state !== StateType.COMPLETED,
    error: openError ?? (state.isError ? state.statusMessage : null), reload, open
  }
}

/** The variant's helper programs (ComfyUI, audio.cpp ...): their state, polled while the view is open, with start, stop and log. */
export const useHelpers = () => {
  const [helpers, setHelpers] = useState<HelperInfo[]>([])
  const [error, setError] = useState<string | null>(null)
  const apply = (r: Envelope<HelperInfo[]>): void => { if (r.ok) { setHelpers(r.data); setError(null) } else setError(messageFor(r.error.code)) }
  const refresh = useCallback(async () => { apply(await getApi().helpers.list()) }, [])
  useEffect(() => {
    void refresh()
    const t = setInterval(() => { void refresh() }, 2000)
    return () => clearInterval(t)
  }, [refresh])
  return {
    helpers, error,
    start: async (id: string) => { apply(await getApi().helpers.start(id)) },
    stop: async (id: string) => { apply(await getApi().helpers.stop(id)) },
    log: async (id: string): Promise<string[]> => { const r = await getApi().helpers.log(id); return r.ok ? r.data : [] },
    /** Resolves to an error message, or null when it worked. */
    save: async (input: HelperInput): Promise<string | null> => { const r = await getApi().helpers.save(input); apply(r); return r.ok ? null : r.error.message },
    remove: async (id: string) => { apply(await getApi().helpers.remove(id)) },
    pick: async (kind: 'file' | 'folder'): Promise<string | null> => { const r = await getApi().helpers.pick(kind); return r.ok ? r.data : null }
  }
}

/** What Chakra's registry holds about the apps: the CLI each runs and the one data folder. Reloaded after every change. */
export const useRegistry = () => {
  const [apps, setApps] = useState<AppSetting[]>([])
  const [data, setData] = useState<DataLocation | null>(null)
  const [error, setError] = useState<string | null>(null)
  const refresh = useCallback(async () => {
    const [a, d] = await Promise.all([getApi().registry.apps(), getApi().registry.dataGet()])
    if (a.ok) setApps(a.data)
    if (d.ok) setData(d.data)
    setError(!a.ok ? messageFor(a.error.code) : !d.ok ? messageFor(d.error.code) : null)
  }, [])
  useEffect(() => { void refresh() }, [refresh])
  /** The CLI an app runs: a full path, or '' for the one it ships. Resolves to an error message or null. */
  const setCli = async (slug: string, path: string): Promise<string | null> => { const r = await getApi().registry.setCli(slug, path); if (r.ok) setApps(r.data); return r.ok ? null : r.error.message }
  /** Moves every app to another data folder; refused while the current one holds anything. Resolves to an error message or null. */
  const setData_ = async (path: string): Promise<string | null> => { const r = await getApi().registry.dataSet(path); if (r.ok) setData(r.data); return r.ok ? null : r.error.message }
  const pick = async (kind: 'file' | 'folder'): Promise<string | null> => { const r = await getApi().helpers.pick(kind); return r.ok ? r.data : null }
  return { apps: apps.filter((a) => a.present), data, error, setCli, setData: setData_, pick, refresh }
}

/** The window's tabs (launcher first, then open apps) with switch and close. Updates on every change made in main. */
export const useTabs = () => {
  const [state, setState] = useState<TabsState>({ tabs: [], active: null })
  useEffect(() => {
    const api = getApi()
    let live = true
    void api.tabs.state().then((s) => { if (live && 'tabs' in s) setState(s) })
    const off = api.tabs.onChange(setState)
    return () => { live = false; off() }
  }, [])
  return {
    ...state,
    activate: (id: string | null) => void getApi().tabs.activate(id),
    close: (id: string) => void getApi().tabs.close(id),
    home: (id: string) => void getApi().tabs.home(id),
    closeAll: () => getApi().tabs.closeAll()
  }
}

/** Pending quarantine entries with the resolution actions. Every action reloads the list. */
export const useQuarantine = (status = 'pending') => {
  const [entries, setEntries] = useState<QuarantineEntry[]>([])
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const reload = useCallback(async () => {
    const r = await call<{ entries: QuarantineEntry[] }>('quarantine.list', { status })
    if (r.ok) { setEntries(r.data.entries); setError(null) } else setError(errText(r.error))
  }, [status])
  useEffect(() => { void reload() }, [reload])
  const act = async (op: Op, payload: Record<string, unknown>): Promise<MutationResult> => {
    setBusy(true)
    const r = await call<{ row?: Row; newIssues?: number }>(op, payload)
    setBusy(false)
    if (!r.ok) { const e = errText(r.error); setError(e); return { ok: false, error: e } }
    await reload()
    return { ok: true, error: null, row: r.data.row }
  }
  return {
    entries, error, busy, reload,
    reject: (id: string) => act('quarantine.reject', { id }),
    acceptSheets: (id: string) => act('quarantine.acceptSheets', { id }),
    applyLocal: (id: string) => act('quarantine.applyLocal', { id }),
    fix: (id: string, record: Row) => act('quarantine.fix', { id, record }),
    deleteRecord: (id: string) => act('quarantine.deleteRecord', { id }),
    scan: () => act('quarantine.scan', {})
  }
}

/** Number of pending quarantine entries, for badges. */
export const useQuarantineCount = () => {
  const [count, setCount] = useState(0)
  const reload = useCallback(async () => {
    const r = await call<{ count: number }>('quarantine.count')
    if (r.ok) setCount(r.data.count)
  }, [])
  useEffect(() => { void reload() }, [reload])
  return { count, reload }
}
