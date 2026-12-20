import { queryOptions, useMutation, useQueryClient, useSuspenseQuery } from '@tanstack/react-query'

import { api, unwrap } from '@/lib/api/client'

/**
 * Every read the dashboard makes, as TanStack Query options, and every write, as a mutation.
 * Components never fetch: they use these. Every read is keyed under its Client, so a write
 * refreshes everything shown for that Client.
 */

export const servedClientQuery = queryOptions({
  queryKey: ['served-client'] as const,
  queryFn: async () => unwrap(await api.GET('/api/served-client')),
  staleTime: Infinity,
})

/** The Client this process serves, named as the API names it. */
export function useClient(): string {
  return useSuspenseQuery(servedClientQuery).data.client
}

export const clientQueries = {
  all: (client: string) => ['clients', client] as const,

  name: (client: string) =>
    queryOptions({
      queryKey: [...clientQueries.all(client), 'name'] as const,
      queryFn: async () =>
        unwrap(await api.GET('/api/clients/{client}', { params: { path: { client } } })),
    }),

  threads: (client: string) =>
    queryOptions({
      queryKey: [...clientQueries.all(client), 'threads'] as const,
      queryFn: async () =>
        unwrap(await api.GET('/api/clients/{client}/threads', { params: { path: { client } } })),
    }),

  thread: (client: string, thread: string) =>
    queryOptions({
      queryKey: [...clientQueries.all(client), 'threads', thread] as const,
      queryFn: async () =>
        unwrap(
          await api.GET('/api/clients/{client}/threads/{thread}', {
            params: { path: { client, thread } },
          }),
        ),
    }),

  outbox: (client: string) =>
    queryOptions({
      queryKey: [...clientQueries.all(client), 'outbox'] as const,
      queryFn: async () =>
        unwrap(await api.GET('/api/clients/{client}/outbox', { params: { path: { client } } })),
    }),

  /** Every run, oldest first, and what drafting from Guidance cost outside them. */
  runs: (client: string) =>
    queryOptions({
      queryKey: [...clientQueries.all(client), 'runs'] as const,
      queryFn: async () =>
        unwrap(await api.GET('/api/clients/{client}/runs', { params: { path: { client } } })),
    }),

  /** One run's decisions, in the order made. */
  runDecisions: (client: string, runId: number) =>
    queryOptions({
      queryKey: [...clientQueries.all(client), 'runs', runId, 'decisions'] as const,
      queryFn: async () =>
        unwrap(
          await api.GET('/api/clients/{client}/runs/{run_id}/decisions', {
            params: { path: { client, run_id: runId } },
          }),
        ),
    }),

  /** Read from the Client's folder every time the Setup screen loads, so a file edited since
   * shows at once. */
  setup: (client: string) =>
    queryOptions({
      queryKey: [...clientQueries.all(client), 'setup'] as const,
      queryFn: async () =>
        unwrap(await api.GET('/api/clients/{client}/setup', { params: { path: { client } } })),
      staleTime: 0,
    }),
}

/** Refresh every read for the Client once a write has finished, whether it worked or not. */
function useRefresh(client: string) {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: clientQueries.all(client) })
}

export function useApprove(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async (draftId: number) =>
      unwrap(
        await api.POST('/api/clients/{client}/drafts/{draft_id}/approve', {
          params: { path: { client, draft_id: draftId } },
        }),
      ),
    onSettled: refresh,
  })
}

/** Replace a waiting Draft's body. The API refuses an edit that fails a code check, with why. */
export function useEdit(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async ({ draftId, body }: { draftId: number; body: string }) =>
      unwrap(
        await api.POST('/api/clients/{client}/drafts/{draft_id}/edit', {
          params: { path: { client, draft_id: draftId } },
          body: { body },
        }),
      ),
    onSettled: refresh,
  })
}

export function useReject(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async (draftId: number) => {
      unwrap(
        await api.POST('/api/clients/{client}/drafts/{draft_id}/reject', {
          params: { path: { client, draft_id: draftId } },
        }),
      )
    },
    onSettled: refresh,
  })
}

export function useApproveAll(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/clients/{client}/drafts/approve-all', {
          params: { path: { client } },
        }),
      ),
    onSettled: refresh,
  })
}

/**
 * Answer an open Hand-off with Guidance: the Writer drafts from it. A Draft that fails its checks
 * comes back failed, and the Hand-off stays open; a refusal or a model error is an error.
 */
export function useDraftFromHandoff(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async ({ handoffId, guidance }: { handoffId: number; guidance: string }) =>
      unwrap(
        await api.POST('/api/clients/{client}/handoffs/{handoff_id}/draft', {
          params: { path: { client, handoff_id: handoffId } },
          body: { guidance },
        }),
      ),
    onSettled: refresh,
  })
}

/** Close an open Hand-off with a note. No email is drafted. */
export function useResolveHandoff(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async ({ handoffId, note }: { handoffId: number; note: string }) =>
      unwrap(
        await api.POST('/api/clients/{client}/handoffs/{handoff_id}/resolve', {
          params: { path: { client, handoff_id: handoffId } },
          body: { note },
        }),
      ),
    onSettled: refresh,
  })
}
