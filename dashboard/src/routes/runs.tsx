import { createFileRoute } from '@tanstack/react-router'

import { RunsScreen } from '@/features/runs/runs-screen'
import { clientQueries, servedClientQuery } from '@/lib/queries'

/** Which run is picked, kept in the address so a link opens it. With none, the latest is. */
export interface RunsSearch {
  run?: number
}

export const Route = createFileRoute('/runs')({
  validateSearch: (search: Record<string, unknown>): RunsSearch => {
    const run = Number(search.run)
    return Number.isInteger(run) && run > 0 ? { run } : {}
  },
  loader: async ({ context: { queryClient } }) => {
    const { client } = await queryClient.ensureQueryData(servedClientQuery)
    await queryClient.ensureQueryData(clientQueries.runs(client))
  },
  component: RunsScreen,
})
