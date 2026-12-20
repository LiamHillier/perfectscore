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

/** A request the API answered with an error, carrying the one-line reason it gave. */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
  }
}

/** The data of a successful response; otherwise throws an `ApiError` with the API's reason. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    throw new ApiError(result.response.status, detailOf(result.error, result.response))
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
