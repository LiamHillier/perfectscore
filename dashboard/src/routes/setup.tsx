import { createFileRoute } from '@tanstack/react-router'

import { SetupScreen } from '@/features/setup/setup-screen'
import { clientQueries, servedClientQuery } from '@/lib/queries'

export const Route = createFileRoute('/setup')({
  loader: async ({ context: { queryClient } }) => {
    const { client } = await queryClient.ensureQueryData(servedClientQuery)
    await Promise.all([
      queryClient.ensureQueryData(clientQueries.setup(client)),
      queryClient.ensureQueryData(clientQueries.dataFiles(client)),
    ])
  },
  component: SetupScreen,
})
