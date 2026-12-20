import { createFileRoute } from '@tanstack/react-router'

import { isFilter, type Filter } from '@/features/threads/lists'
import { ThreadsScreen } from '@/features/threads/threads-screen'
import { clientQueries } from '@/lib/queries'

/** Which filter is on and which Thread is picked, kept in the address so a link opens them. */
export interface ThreadsSearch {
  filter?: Filter
  thread?: string
}

export const Route = createFileRoute('/clients/$client/threads')({
  validateSearch: (search: Record<string, unknown>): ThreadsSearch => ({
    ...(isFilter(search.filter) ? { filter: search.filter } : {}),
    ...(typeof search.thread === 'string' && search.thread ? { thread: search.thread } : {}),
  }),
  loader: async ({ context: { queryClient }, params: { client } }) => {
    await Promise.all([
      queryClient.ensureQueryData(clientQueries.threads(client)),
      queryClient.ensureQueryData(clientQueries.outbox(client)),
    ])
  },
  component: ThreadsScreen,
})
