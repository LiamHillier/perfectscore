import { createFileRoute, redirect } from '@tanstack/react-router'

/** Threads is the first screen. */
export const Route = createFileRoute('/')({
  beforeLoad: () => {
    throw redirect({ to: '/threads' })
  },
})
