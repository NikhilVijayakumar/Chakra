import { accessSync, constants, statSync } from 'node:fs'
import { ChakraConnection, connectionFor, runnerFor } from './connection'
import { SUPPORTED_API_VERSION } from '../shared/contract'
import type { DoctorCheck, Envelope, VerifyResult } from '../shared/contract'

const fail = (code: string, message: string): Envelope<never> => ({ ok: false, error: { code, message } })

/** The path is user supplied: require an existing regular, executable file. */
export const validateCliPath = (p: string): string | null => {
  try {
    if (!statSync(p).isFile()) return 'CLI path is not a file'
    if (process.platform !== 'win32') accessSync(p, constants.X_OK)
    return null
  } catch {
    return 'CLI file does not exist or is not executable'
  }
}

/** Run one operation on the shared persistent adhara-sutra session for this CLI. */
export const runCli = (
  cliPath: string,
  group: string,
  command: string,
  payload: Record<string, unknown> = {},
  timeoutMs = 30_000,
  own = false
): Promise<Envelope<unknown>> => (own ? runnerFor(cliPath) : connectionFor(cliPath)).call(group, command, payload, timeoutMs)

/**
 * version -> apiVersion -> doctor. A candidate path is probed on its own short-lived session so verifying it never
 * disturbs the working one; pass `conn` (for example the shared session) to reuse a session instead.
 */
export const verifyCli = async (cliPath: string, conn?: ChakraConnection): Promise<Envelope<VerifyResult>> => {
  const bad = conn ? null : validateCliPath(cliPath)
  if (bad) return fail('cli_unavailable', bad)
  const probe = conn ?? new ChakraConnection(cliPath)
  try {
    return await probeCli(probe)
  } finally {
    if (!conn) await probe.close()
  }
}

const probeCli = async (c: ChakraConnection): Promise<Envelope<VerifyResult>> => {
  const v = await c.call('meta', 'version')
  if (!v.ok) return v
  const { version, apiVersion } = v.data as { version?: unknown; apiVersion?: unknown }
  if (typeof version !== 'string' || apiVersion !== SUPPORTED_API_VERSION) {
    return fail('cli_incompatible', `CLI apiVersion ${String(apiVersion)} is not supported (expected ${SUPPORTED_API_VERSION})`)
  }
  const d = await c.call('meta', 'doctor')
  if (!d.ok) return d
  const checks = ((d.data as { checks?: DoctorCheck[] }).checks ?? []).filter(
    (c) => c && typeof c.id === 'string' && typeof c.ok === 'boolean'
  )
  return { ok: true, data: { version, apiVersion, checks, healthy: checks.every((c) => c.ok) } }
}
