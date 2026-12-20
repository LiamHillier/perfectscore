import { createFileRoute, redirect } from '@tanstack/react-router'

/** A Client opens on Threads. */
export const Route = createFileRoute('/clients/$client/')({
  beforeLoad: ({ params }) => {
    throw redirect({ to: '/clients/$client/threads', params })
  },
})
