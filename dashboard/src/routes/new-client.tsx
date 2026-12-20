import { createFileRoute } from '@tanstack/react-router'

import { NewClientScreen } from '@/features/clients/new-client-screen'

export const Route = createFileRoute('/new-client')({
  component: NewClientScreen,
})
