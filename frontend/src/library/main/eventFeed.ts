import { watch, type FSWatcher } from 'node:fs'
import { basename, dirname } from 'node:path'
import { runCli } from './cliClient'

/** The channel an app page listens on (`window.chakra.app.onEvent`). */
export const EVENT_CHANNEL = 'plot:event'

export interface FeedEvent { seq: number; projectId: string; kind: string; ref: string; at: number; project?: string }
interface Answer { events: FeedEvent[]; last: number; path: string; behind: boolean }

export interface EventFeedOptions {
  cliPath: () => Promise<string | null>
  /** Every event batch, for the open app pages. */
  deliver: (channel: string, data: { events: FeedEvent[]; last: number; behind: boolean }) => void
  /** The events that need the owner (`attention:*`), for a desktop notification. The host decides whether to show one. */
  attention?: (events: FeedEvent[]) => void
  /** Wait after the last file change before reading (a write touches the file several times). */
  debounceMs?: number
  /** Wait before trying again when the studio cannot be read yet. */
  retryMs?: number
}

/**
 * Pushes studio changes to the open pages. The backend writes one `app_event` row per task write, whoever wrote it; this watches the
 * studio database file, and after a short quiet time asks for the events after the last sequence number it saw. Nothing is polled:
 * a read happens only after the file changed. Events carry ids, never text.
 */
export const startEventFeed = (o: EventFeedOptions): { stop: () => void } => {
  let last: number | null = null
  let watcher: FSWatcher | null = null
  let timer: ReturnType<typeof setTimeout> | null = null
  let retry: ReturnType<typeof setTimeout> | null = null
  let reading = false
  let again = false
  let stopped = false
  const ask = async (since?: number): Promise<Answer | null> => {
    const cli = await o.cliPath()
    if (!cli) return null
    const r = await runCli(cli, 'studio', 'plot-event-list', since === undefined ? {} : { since })
    return r.ok ? (r.data as Answer) : null
  }
  const drain = async (): Promise<void> => {
    if (reading) { again = true; return }
    reading = true
    try {
      do {
        again = false
        const a = last === null ? null : await ask(last)
        if (!a) break
        last = a.last
        if (a.events.length) {
          o.deliver(EVENT_CHANNEL, { events: a.events, last: a.last, behind: a.behind })
          const need = a.events.filter((e) => e.kind.startsWith('attention:'))
          if (need.length) o.attention?.(need)
        }
        if (a.behind) again = true  // more waiting than one answer carries
      } while (again && !stopped)
    } finally { reading = false }
  }
  const begin = async (): Promise<void> => {
    if (stopped) return
    const a = await ask().catch(() => null)  // no number: the newest one, and the file to watch
    if (!a?.path) { retry = setTimeout(() => { void begin() }, o.retryMs ?? 15_000); return }  // not set up or not signed in yet: try again later
    last = a.last
    const dir = dirname(a.path), file = basename(a.path)
    try {
      watcher = watch(dir, (_e, name) => {
        if (!name || !name.startsWith(file)) return
        if (timer) clearTimeout(timer)
        timer = setTimeout(() => { void drain() }, o.debounceMs ?? 150)
      })
      watcher.on('error', () => { watcher?.close(); watcher = null; retry = setTimeout(() => { void begin() }, o.retryMs ?? 15_000) })
    } catch { retry = setTimeout(() => { void begin() }, o.retryMs ?? 15_000) }
  }
  void begin()
  return { stop: () => { stopped = true; watcher?.close(); if (timer) clearTimeout(timer); if (retry) clearTimeout(retry) } }
}
