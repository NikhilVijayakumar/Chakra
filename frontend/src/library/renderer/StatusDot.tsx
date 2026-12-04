import { StatusDot as PratiStatusDot } from '@nikhilvijayakumar/prati'
import type { StatusDotTone } from '@nikhilvijayakumar/prati'
import { useStrings } from './prefs'

export type DotState = 'ok' | 'error' | 'warn' | 'idle'
const tone: Record<DotState, StatusDotTone> = { ok: 'ok', error: 'error', warn: 'warning', idle: 'default' }

/** Prati's status dot: green ok, red error, amber warning, grey idle. Keeps `data-state` for tests and styling. */
export const StatusDot = ({ state, label, size = 10 }: { state: DotState; label?: string; size?: number }) => {
  const s = useStrings()
  const word = { ok: s.stateOk, error: s.stateError, warn: s.stateWarn, idle: s.statePending }[state]
  return (
    <span data-state={state} style={{ display: 'inline-flex' }}>
      <PratiStatusDot tone={tone[state]} size={size} ariaLabel={label ?? word} />
    </span>
  )
}
