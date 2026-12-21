import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createMemoryHistory, RouterProvider } from '@tanstack/react-router'
import { render } from '@testing-library/react'
import type { ReactNode } from 'react'
import { expect, vi } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { formatsQuery } from '@/lib/queries'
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

/**
 * `GET /api/clients`'s answer: the Clients in the clients folder, each named by its folder unless
 * a name is given, with the dashboard opening on the first.
 */
export function clientList(...clients: Array<string | Partial<Schemas['ListedClient']> & { client: string }>): Response {
  const listed = clients.map((each) => {
    const given = typeof each === 'string' ? { client: each } : each
    return { name: given.client, tagline: null, problem: null, ...given }
  })
  return json(200, { clients: listed, opens_on: listed[0]?.client ?? null })
}

/** `GET /api/formats`'s answer, as the API gives it for every Client. */
export const FORMATS: Schemas['Formats'] = {
  data_files: [
    { kind: 'fact sheet', name: 'fact-sheet.csv', header: 'fact,detail' },
    { kind: 'do-not-contact list', name: 'do-not-contact.csv', header: 'email_domain,added' },
    { kind: 'business list', name: 'prospects.csv', header: null },
    { kind: 'fact changes', name: 'fact-changes.csv', header: 'fact,new detail' },
    { kind: 'replies', name: 'replies.csv', header: 'thread,received_at,message' },
  ],
  inbox_files: ['business list', 'fact changes', 'replies'],
  operators: [
    { operator: 'is one of', takes: 'list' },
    { operator: 'is not one of', takes: 'list' },
    { operator: 'in ranges', takes: 'list' },
    { operator: 'equals', takes: 'one' },
    { operator: 'is not empty', takes: 'none' },
  ],
  required_fields: ['id', 'business', 'email'],
}

/** The answer to `GET /api/formats`. */
export function formats(): Response {
  return json(200, FORMATS)
}

/** Render a part of a screen on its own, with the API's formats already read. */
export function renderWithFormats(ui: ReactNode) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  queryClient.setQueryData(formatsQuery.queryKey, FORMATS)
  return render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>)
}

type Answer = Response | ((request: Request) => Response | Promise<Response>)

/**
 * Answer every request from `table`, keyed by method and path ('GET /api/clients').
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

/**
 * Every part of the page that scrolls is `relative`: the containing block of what it holds. So
 * nothing absolutely positioned inside it, such as a label only a screen reader reads, is placed
 * against the page instead, where it would make the page itself scroll. jsdom lays nothing out, so
 * this reads each part's classes.
 */
export function expectEveryScrollingPartToHoldItsContent() {
  const scrolling = [...document.body.querySelectorAll<HTMLElement>('[class*="overflow"]')].filter((element) =>
    [...element.classList].some((name) => /(^|:)overflow(-[xy])?-(auto|scroll)$/.test(name)),
  )
  expect(scrolling.length).toBeGreaterThan(0)
  for (const element of scrolling) {
    expect(element.classList.contains('relative'), `scrolls but is not relative: ${element.className}`).toBe(true)
  }
}
