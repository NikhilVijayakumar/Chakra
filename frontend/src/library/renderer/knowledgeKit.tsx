// What every Knowledge screen shares: the way to Chakra, the texts, and a loader. Kept apart so the screens can sit in separate files.
import { Alert, Snackbar } from '@mui/material'
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import type { Op } from '../shared/contract'
import { call } from './api'
import { K } from './strings.knowledge'

export interface Res<T> {
  isError: boolean
  statusMessage: string
  data: T | null
}
/** How a screen reaches Chakra. The Chakra window uses its own bridge; a hosted app passes its own (`send`). */
export type KnowledgeSend = (
  name: string,
  payload?: Record<string, unknown>
) => Promise<{ ok: true; data: unknown } | { ok: false; error: { message: string } }>
let send: KnowledgeSend = (name, payload) => call(name as Op, payload) as ReturnType<KnowledgeSend>
/** A hosted app has one transport for its whole life. */
export const useTransport = (s?: KnowledgeSend): KnowledgeSend => {
  if (s) send = s
  return send
}
/** One operation, shaped as the screens read it. Never throws. */
const READS =
  /^knowledge\.(health|storeList|flowOptions|flowList|people|doc|templates|chat|graph(Get|Tree|Search|Map|Analyse|AuditStatus|Versions)|job(Status)|layers|legacyPreview|health[A-Za-z]*)$/
export const op = async <T,>(name: string, payload?: Record<string, unknown>): Promise<Res<T>> => {
  const r = await send(name, payload)
  if (!READS.test(name)) kept.clear() // a write: what was kept may be old now (screens ask again when they next open, or at Refresh)
  return r.ok
    ? { isError: false, statusMessage: '', data: r.data as T }
    : { isError: true, statusMessage: r.error.message, data: null }
}
/** The texts: Chakra's English, with whatever an app changes or translates (`texts`). */
export const TextCtx = createContext<Record<string, string>>(K)
export const useT = () => {
  const own = useContext(TextCtx)
  return (key: string): string => own[key] ?? K[key] ?? key
}
// What a read returned is kept until someone asks again (the Refresh button, or `reload`): a tab, or another page of the same app, shows what is kept instead of asking Chakra again.
const kept = new Map<string, unknown>()
const asking = new Map<string, Promise<Res<unknown>>>()
const watchers = new Set<() => void>()
/** Forget what was kept and tell every screen to ask again: after anything that changes knowledge. */
export const refreshKnowledge = (): void => {
  kept.clear()
  watchers.forEach((w) => w())
}
/** The data of one read operation, its error, and `reload` (which asks again). `enabled` false waits (nothing is asked). */
export const useLoad = <T,>(name: string, payload?: Record<string, unknown>, enabled = true) => {
  const key = JSON.stringify(payload ?? {})
  const id = `${name}|${key}`
  const [data, setData] = useState<T | null>((kept.get(id) as T | undefined) ?? null)
  const [error, setError] = useState('')
  const ask = useCallback(
    async (again: boolean) => {
      if (!again && kept.has(id)) return setData(kept.get(id) as T)
      // two screens asking for the same thing at once share one call
      const running = asking.get(id) ?? op<unknown>(name, JSON.parse(key))
      asking.set(id, running)
      const r = await running
      asking.delete(id)
      setError(r.isError ? r.statusMessage || name : '')
      if (!r.isError) {
        kept.set(id, r.data)
        setData(r.data as T)
      }
    },
    [name, key, id]
  )
  const reload = useCallback(() => ask(true), [ask])
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (enabled) void ask(false)
  }, [ask, enabled])
  useEffect(() => {
    const again = () => void ask(true)
    watchers.add(again)
    return () => void watchers.delete(again)
  }, [ask])
  return { data, error, reload }
}
export const useToast = () => {
  const [msg, setMsg] = useState<{ text: string; severity: 'success' | 'error' } | null>(null)
  const show = useCallback(
    (text: string, severity: 'success' | 'error' = 'success') => setMsg({ text, severity }),
    []
  )
  const node = (
    <Snackbar open={msg !== null} autoHideDuration={6000} onClose={() => setMsg(null)}>
      <Alert severity={msg?.severity ?? 'info'} onClose={() => setMsg(null)}>
        {msg?.text}
      </Alert>
    </Snackbar>
  )
  return { show, node }
}

/** What an app may change in the pictures. */
export interface MapNodeView {
  id: string
  store: string
  kind: string
  title: string
  status: string
  reads: number
  chars: number
  age: number | null
  excerpt: string
  reasons: string[]
  archived?: boolean
}
export interface MapEdgeView {
  from: string
  to: string
  kind: string
}
export interface KnowledgeLook {
  /** Colour of each status (`healthy`, `missing`, `weak`, `thin`, `conflicting`, `stale`, `unused`). */
  colors?: Record<string, string>
  /** Style and label (a text key or plain text) of each kind of link; a kind of your own in `links` is added here. */
  edges?: Record<string, { color: string; dash?: string; width?: number; label?: string }>
  /** Where each node goes, in a `size` x `size` canvas. Nodes you leave out keep Chakra's place. */
  layout?: (
    nodes: MapNodeView[],
    edges: MapEdgeView[],
    size: number
  ) => Record<string, { x: number; y: number }>
  size?: number
  /** Shape of each kind of node: circle, square, diamond, triangle, ring, cross, hexagon or star. */
  shapes?: Record<
    string,
    'circle' | 'square' | 'diamond' | 'triangle' | 'ring' | 'cross' | 'hexagon' | 'star'
  >
  /** Draw a node yourself (SVG, at the node's x and y); return nothing to keep Chakra's shape. */
  node?: (
    n: MapNodeView & { x: number; y: number; r: number },
    c: { fill: string; picked: boolean; shape: string; onPick: () => void }
  ) => ReactNode | undefined
  /** Links worked out from the nodes, in the app's own terms (same owner, same word, same division). Drawn with the kind you name in `edges`. */
  deriveLinks?: (nodes: MapNodeView[], edges: MapEdgeView[]) => MapEdgeView[]
  /** Thresholds for the health report: `staleDays`, `unusedDays`, `memoryDays`, `coverage` (0 to 1). */
  rules?: { staleDays?: number; unusedDays?: number; memoryDays?: number; coverage?: number }
  /** Links Chakra can't know: `{from, to, kind?}` by node id. */
  links?: { from: string; to: string; kind?: string }[]
}
export const LookCtx = createContext<KnowledgeLook>({})
export const useLook = () => useContext(LookCtx)
