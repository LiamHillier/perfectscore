import { createFileRoute } from '@tanstack/react-router'

import { SetupScreen } from '@/features/setup/setup-screen'
import { clientQueries, formatsQuery } from '@/lib/queries'

export const Route = createFileRoute('/clients/$client/setup')({
  loader: async ({ context: { queryClient }, params: { client } }) => {
    await Promise.all([
      queryClient.ensureQueryData(clientQueries.setup(client)),
      queryClient.ensureQueryData(clientQueries.dataFiles(client)),
      queryClient.ensureQueryData(formatsQuery),
    ])
  },
  component: SetupScreen,
})
