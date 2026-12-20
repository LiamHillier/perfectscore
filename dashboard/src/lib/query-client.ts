import { QueryClient } from '@tanstack/react-query'

/**
 * The one cache every screen reads through. A read is refreshed when the window regains focus,
 * so a Draft withdrawn by a run while the screen is open leaves it on the next read. A read
 * stays fresh for a moment, so a screen does not read again what its loader has just read.
 */
export function createQueryClient(): QueryClient {
  return new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 2_000 } } })
}
