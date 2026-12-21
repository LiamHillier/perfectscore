import { createFileRoute } from '@tanstack/react-router'

import { NewClientScreen } from '@/features/clients/new-client-screen'
import { formatsQuery } from '@/lib/queries'

export const Route = createFileRoute('/new-client')({
  loader: ({ context: { queryClient } }) => queryClient.ensureQueryData(formatsQuery),
  component: NewClientScreen,
})
