import { HttpStatusCode, ServerResponse } from '@nikhilvijayakumar/astra'
import type { ChakraApi, Envelope, Op } from '../shared/contract'
import { messageFor } from './strings'

export const getApi = (): ChakraApi => {
  if (!window.chakra) throw new Error('window.chakra is missing: call exposeChakra() in your preload script')
  return window.chakra
}

/** Typed call that never throws: bridge failures become an error envelope. */
export const call = async <T,>(op: Op, payload?: Record<string, unknown>): Promise<Envelope<T>> => {
  try {
    return await getApi().call<T>(op, payload)
  } catch {
    return { ok: false, error: { code: 'internal', message: 'bridge failure' } }
  }
}

const STATUS: Record<string, HttpStatusCode> = {
  not_found: HttpStatusCode.NOT_FOUND, invalid_credentials: HttpStatusCode.UNAUTHORIZED, app_access_denied: HttpStatusCode.UNAUTHORIZED,
  invalid_request: HttpStatusCode.BAD_REQUEST, validation_failed: HttpStatusCode.BAD_REQUEST, cli_unavailable: HttpStatusCode.INTERNET_ERROR
}

/** An envelope as an astra `ServerResponse`, so astra's `useDataState` can drive loading/error/data for any call. */
export const toServerResponse = <T, R = T>(e: Envelope<T>, pick?: (d: T) => R): ServerResponse<R> =>
  e.ok
    ? ServerResponse.success({ status: HttpStatusCode.SUCCESS, statusMessage: 'OK', data: (pick ? pick(e.data) : e.data) as R })
    : ServerResponse.error({
        status: STATUS[e.error.code] ?? HttpStatusCode.INTERNAL_SERVER_ERROR,
        statusMessage: e.error.code === 'validation_failed' ? e.error.message : messageFor(e.error.code)
      })

/** `call` shaped for astra's `useDataState`. */
export const callServer = async <T, R = T>(op: Op, payload?: Record<string, unknown>, pick?: (d: T) => R): Promise<ServerResponse<R>> =>
  toServerResponse(await call<T>(op, payload), pick)
