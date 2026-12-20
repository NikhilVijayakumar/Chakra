// Making knowledge and auditing it take minutes and run a model. They are carried out here, in the app's main process, one story after another, so the person can leave the page and use the rest of the app.
// It runs in the signed-in session (the person's own appId and actorId), never in the background service. Closing the app stops it: a story that was not finished is still there, and starting again continues it.
import type { Envelope } from '../shared/contract'
import { runCli } from './cliClient'

export interface JobStep {
  title: string
  /** Make the story first: `start` (knowledge of a node) or `graph-audit-start` (an audit of the graph). */
  start?: { command: 'start' | 'graph-audit-start'; payload: Record<string, unknown> }
  /** Or run a story that already exists. */
  runId?: string
}
export interface Job {
  id: string
  label: string
  state: 'running' | 'done' | 'stopped'
  total: number
  done: number
  current: string
  phase: string
  failed: string[]
  at: number
}

const PRESSES = 6 // one press of `flow-run` carries out up to 20 tasks; a story that is not live after this many stops here and is run again from the page
let job: Job | null = null
let stopping = false

const ok = <T>(data: T): Envelope<T> => ({ ok: true, data }) as Envelope<T>
const fail = (code: string, message: string): Envelope<never> => ({ ok: false, error: { code, message } }) as Envelope<never>

const work = async (cli: string, who: Record<string, unknown>, steps: JobStep[], j: Job): Promise<void> => {
  try {
    for (const s of steps) {
      if (stopping) break
      j.current = s.title
      j.phase = ''
      let runId = s.runId
      let dispatch = false
      if (s.start) {
        const made = await runCli(cli, 'knowledge', s.start.command, { ...s.start.payload, ...who }, 180_000, true)
        if (!made.ok) j.failed.push(`${s.title}: ${made.error.message}`)
        else runId = (made.data as { run?: { id?: string } } | undefined)?.run?.id
      }
      for (let i = 0; runId && (i < PRESSES || dispatch) && !stopping; i++) {
        const r = await runCli(cli, 'knowledge', 'flow-run', { ...who, runId }, 900_000, true)
        if (!r.ok) {
          j.failed.push(`${s.title}: ${r.error.message}`)
          break
        }
        const run = (r.data as { run?: { id?: string; phase?: string; status?: string; note?: string; dispatch?: boolean } } | undefined)?.run
        runId = run?.id || runId
        dispatch = !!run?.dispatch
        j.phase = run?.phase ?? ''
        if (run?.status === 'ready' || run?.status === 'running') continue
        if (run?.status !== 'live') j.failed.push(`${s.title}: ${run?.status ?? 'no answer'}${run?.note ? ` (${run.note})` : ''}`)
        break
      }
      j.done++
    }
  } catch (e) {
    j.failed.push(e instanceof Error ? e.message : String(e))
  }
  j.state = stopping ? 'stopped' : 'done'
  j.current = ''
  j.phase = ''
}

/** `knowledge.jobStart {label, steps}`, `knowledge.jobStatus`, `knowledge.jobStop`: one job at a time. */
export const knowledgeJob = (op: string, cli: string, body: Record<string, unknown>): Envelope<unknown> => {
  if (op === 'knowledge.jobStatus') return ok({ job })
  if (op === 'knowledge.jobStop') {
    stopping = job?.state === 'running'
    return ok({ job })
  }
  if (job?.state === 'running') return fail('busy', 'A knowledge job is already running: wait for it or stop it.')
  const steps = (Array.isArray(body.steps) ? (body.steps as JobStep[]) : []).filter(
    (s) => s && typeof s.title === 'string' && (s.runId ? typeof s.runId === 'string' : s.start && ['start', 'graph-audit-start'].includes(s.start.command))
  )
  if (!steps.length) return fail('invalid_request', 'there is nothing to run')
  const who = Object.fromEntries(['appId', 'actorId'].filter((k) => k in body).map((k) => [k, body[k]])) // decided by the host, never by the page
  stopping = false
  job = { id: String(Date.now()), label: String(body.label ?? 'Knowledge'), state: 'running', total: steps.length, done: 0, current: '', phase: '', failed: [], at: Date.now() }
  void work(cli, who, steps, job)
  return ok({ job })
}
