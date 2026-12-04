import { ConnectionBadge } from '@nikhilvijayakumar/prati'
import { ChakraProviders } from './ChakraProviders'
import { useCliConnection } from './hooks'
import { useStrings } from './prefs'
import type { DotState } from './StatusDot'

const dotFor: Record<string, DotState> = { checking: 'idle', connected: 'ok', unhealthy: 'warn', disconnected: 'error' }

/** Prati connection badge for the CLI: connected and healthy, needs attention, or not connected. */
export const CliStatusBadge = ({ pollMs = 0, showLabel = false }: { pollMs?: number; showLabel?: boolean }) => {
  const { state, result } = useCliConnection(pollMs)
  const s = useStrings()
  const label = { checking: s.cliChecking, connected: result ? s.cliConnectedVersion.replace('{version}', result.version) : s.cliConnected, unhealthy: s.cliNeedsAttention, disconnected: s.cliNotConnected }[state]
  return (
    <span data-testid="cli-badge" data-state={dotFor[state]} style={{ display: 'inline-flex' }}>
      <ChakraProviders><ConnectionBadge state={state} label={label} showLabel={showLabel} /></ChakraProviders>
    </span>
  )
}
