import createClient from 'openapi-fetch'

import type { components, paths } from './schema'

/**
 * The one way the dashboard talks to the API. Its types are generated from the API's OpenAPI
 * document (`npm run api:types`), never written by hand. Requests go to the page's own origin.
 */
export const api = createClient<paths>({
  baseUrl: import.meta.env.VITE_API_URL ?? '',
  // Look `fetch` up on each call, not once at import, so a test's stub applies.
  fetch: (request) => globalThis.fetch(request),
})

export type Schemas = components['schemas']

/** A Client file a run would stop on, as the API names it: the file from inside the Client's
 * folder, such as `inbox/2027-02-08/prospects.csv`, and the cause the run would stop with. */
export interface FileRefusal {
  path: string
  cause: string
}

/** A request the API answered with an error, carrying the one-line reason it gave. A refused
 * file save carries the file and the cause apart too, and reads "<file>: <cause>". */
export class ApiError extends Error {
  readonly status: number
  readonly file: FileRefusal | null

  constructor(status: number, detail: string, file: FileRefusal | null = null) {
    super(file === null ? detail : `${file.path}: ${file.cause}`)
    this.name = 'ApiError'
    this.status = status
    this.file = file
  }
}

/** The data of a successful response; otherwise throws an `ApiError` with the API's reason. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    throw new ApiError(result.response.status, detailOf(result.error, result.response), fileOf(result.error))
  }
  return result.data as T
}

function detailOf(error: unknown, response: Response): string {
  if (typeof error === 'object' && error !== null && 'detail' in error) {
    const { detail } = error
    if (typeof detail === 'string') return detail
  }
  return `The dashboard's server answered ${response.status} ${response.statusText}`.trim()
}

function fileOf(error: unknown): FileRefusal | null {
  if (typeof error === 'object' && error !== null && 'path' in error && 'cause' in error) {
    const { path, cause } = error
    if (typeof path === 'string' && typeof cause === 'string') return { path, cause }
  }
  return null
}
