import { createFileRoute, redirect } from '@tanstack/react-router'

import { clientListQuery } from '@/lib/queries'

/** The dashboard opens on the Threads of the Client `serve` named, or else the first by name; with
 * no Client in the clients folder, on New Client. */
export const Route = createFileRoute('/')({
  beforeLoad: async ({ context: { queryClient } }) => {
    const { opens_on: client } = await queryClient.ensureQueryData(clientListQuery)
    throw client === null
      ? redirect({ to: '/new-client' })
      : redirect({ to: '/clients/$client/threads', params: { client } })
  },
})
