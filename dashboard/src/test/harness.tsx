import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createMemoryHistory, RouterProvider } from '@tanstack/react-router'
import { render } from '@testing-library/react'
import { vi } from 'vitest'

import { createAppRouter } from '@/router'

/**
 * The whole dashboard around a screen, for a smoke test: the real routes and cache, with the
 * API answered from a table instead of a server.
 */

/** A JSON response, as the API sends one. */
export function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

type Answer = Response | ((request: Request) => Response | Promise<Response>)

/**
 * Answer every request from `table`, keyed by method and path ('GET /api/served-client').
 * A request nothing answers fails the test. An answer may be a promise, to hold the request
 * open until the test settles it. Returns the requests made, in order.
 */
export function stubApi(table: Record<string, Answer>): Request[] {
  const requests: Request[] = []
  vi.stubGlobal('fetch', async (request: Request) => {
    requests.push(request)
    const key = `${request.method} ${new URL(request.url).pathname}`
    const answer = table[key]
    if (answer === undefined) throw new Error(`Nothing in the api table answers ${key}`)
    return typeof answer === 'function' ? answer(request) : answer.clone()
  })
  return requests
}

/** Open the dashboard at `path`. */
export function renderApp(path: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createAppRouter(queryClient, createMemoryHistory({ initialEntries: [path] }))
  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return { router, queryClient }
}
