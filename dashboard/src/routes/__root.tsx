import { createRootRouteWithContext, Outlet } from '@tanstack/react-router'

import { Shell } from '@/components/shell'
import { ApiError } from '@/lib/api/client'
import { clientListQuery } from '@/lib/queries'
import type { RouterContext } from '@/router'

export const Route = createRootRouteWithContext<RouterContext>()({
  // Read again in the background when stale, so a Client added meanwhile shows on the next screen.
  loader: ({ context }) =>
    context.queryClient.ensureQueryData({ ...clientListQuery, revalidateIfStale: true }),
  component: () => (
    <Shell>
      <Outlet />
    </Shell>
  ),
  errorComponent: ({ error }) => (
    <div role="alert" className="m-9 max-w-[720px] text-14 text-fg-body">
      <h1 className="serif m-0 text-34">The dashboard could not load</h1>
      <p className="mt-2">
        {error instanceof ApiError ? error.message : 'The dashboard’s server did not answer.'}
      </p>
      <p className="mt-2 text-13 text-fg-muted">
        Start it with <code className="font-mono">uv run outreach serve</code> and reload this page.
      </p>
    </div>
  ),
})
