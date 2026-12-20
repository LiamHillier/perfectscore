import { createFileRoute } from '@tanstack/react-router'

import { ApiError } from '@/lib/api/client'

/**
 * Every screen of one Client, named in the address by its folder, so a copied link opens the
 * same Client. A screen that cannot load, such as one for a Client the clients folder does not
 * hold, says why in place of the screen; the sidebar stays, to pick another.
 */
export const Route = createFileRoute('/clients/$client')({
  errorComponent: ({ error }) => (
    <div role="alert" className="m-9 max-w-[720px] text-14 text-fg-body">
      <h1 className="serif m-0 text-34">This Client could not be opened</h1>
      <p className="mt-2">
        {error instanceof ApiError ? error.message : 'The dashboard’s server did not answer.'}
      </p>
      <p className="mt-2 text-13 text-fg-muted">Pick a Client in the sidebar.</p>
    </div>
  ),
})
