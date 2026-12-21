import { queryOptions, useMutation, useQueryClient } from '@tanstack/react-query'
import { useParams } from '@tanstack/react-router'

import { api, ApiError, type Schemas, unwrap } from '@/lib/api/client'

/**
 * Every read the dashboard makes, as TanStack Query options, and every write, as a mutation.
 * Components never fetch: they use these. Every read is keyed under its Client, so a write
 * refreshes everything shown for that Client.
 */

/** Every Client in the clients folder, and the one the dashboard opens on. Read again when the
 * window regains focus, so a Client added to the folder meanwhile shows in the sidebar. */
export const clientListQuery = queryOptions({
  queryKey: ['client-list'] as const,
  queryFn: async () => unwrap(await api.GET('/api/clients')),
})

/** What every Client's files have in common: each data file's name and header, the inbox files
 * in a date's order, the operators a Field rule can use, and the fields every mapping names. The
 * same for the whole session. */
export const formatsQuery = queryOptions({
  queryKey: ['formats'] as const,
  queryFn: async () => unwrap(await api.GET('/api/formats')),
  staleTime: Infinity,
})

/** The Client the screen is for, named as the API names it: from the address. */
export function useClient(): string {
  return useParams({ from: '/clients/$client' }).client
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

  /** The Client's inbox dates, which is next to run, and the date of any run going. While one
   * is going, it is read again every two seconds, so a run started elsewhere is seen to end. */
  simulation: (client: string) =>
    queryOptions({
      queryKey: [...clientQueries.all(client), 'simulation'] as const,
      queryFn: async () =>
        unwrap(await api.GET('/api/clients/{client}/simulation', { params: { path: { client } } })),
      refetchInterval: (query) => (query.state.data?.running ? 2000 : false),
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

  /** The Client's data files word for word, as Setup edits them, read fresh each time. */
  dataFiles: (client: string) =>
    queryOptions({
      queryKey: [...clientQueries.all(client), 'setup', 'files'] as const,
      queryFn: async () =>
        unwrap(await api.GET('/api/clients/{client}/setup/files', { params: { path: { client } } })),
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

/**
 * Run the Client's next inbox date with the real model; the server picks the date. The variable
 * is only the date the button named, so the control can say which date is running.
 */
export function useRunNextDate(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async (_named: string) =>
      unwrap(
        await api.POST('/api/clients/{client}/simulation/run-next', { params: { path: { client } } }),
      ),
    onSettled: refresh,
  })
}

/** Run the Client's last inbox date again with its Fact sheet moved aside: the brief's Run 3. */
export function useRunAgainWithoutFactSheet(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async (_named: string) =>
      unwrap(
        await api.POST('/api/clients/{client}/simulation/run-again-without-fact-sheet', {
          params: { path: { client } },
        }),
      ),
    onSettled: refresh,
  })
}

/** Clear the Client's memory, Outbox file and alerts, so the walk-through can be shown again. */
export function useStartOver(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async () => {
      unwrap(
        await api.POST('/api/clients/{client}/simulation/start-over', { params: { path: { client } } }),
      )
    },
    onSettled: refresh,
  })
}

/**
 * Save the Client's rules file from the rules given. The API checks it as a run reads it and
 * refuses one that fails with the run's message, or any save while a run is going.
 */
export function useSaveRules(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async (rules: Schemas['SetupRules']) => {
      unwrap(
        await api.POST('/api/clients/{client}/setup/rules', {
          params: { path: { client } },
          body: rules,
        }),
      )
    },
    onSettled: refresh,
  })
}

/** Save the Client's identity file. A blank required line is refused with the run's message. */
export function useSaveIdentity(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async (identity: Schemas['SetupIdentity']) => {
      unwrap(
        await api.POST('/api/clients/{client}/setup/identity', {
          params: { path: { client } },
          body: identity,
        }),
      )
    },
    onSettled: refresh,
  })
}

/** Save the Client's Skill file. One the Writer could not load is refused with the reason. */
export function useSaveSkill(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async (skill: Schemas['Skill']) => {
      unwrap(
        await api.POST('/api/clients/{client}/setup/skill', {
          params: { path: { client } },
          body: skill,
        }),
      )
    },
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

/**
 * Replace the file of one part of the setup with text, word for word: the Fact sheet, the
 * do-not-contact list, or any file a run would stop on. The API refuses a file a run would stop
 * on, with the file and the cause.
 */
export function useSaveFileText(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async (saved: Schemas['FileText']) => {
      unwrap(
        await api.POST('/api/clients/{client}/setup/text', {
          params: { path: { client } },
          body: saved,
        }),
      )
    },
    onSettled: refresh,
  })
}

/** An inbox date's files to save: text replaces a file whole, null removes it. */
export type InboxFiles = Partial<Record<Schemas['InboxFile'], string | null>>

/** Change an inbox date's files, adding the date if it is new. Refused once the date has run. */
export function useSaveInboxDate(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async ({ runDate, files }: { runDate: string; files: InboxFiles }) => {
      unwrap(
        await api.POST('/api/clients/{client}/setup/inbox/{run_date}', {
          params: { path: { client, run_date: runDate } },
          body: { files },
        }),
      )
    },
    onSettled: refresh,
  })
}

/** Add new inbox dates, each file with its date: all of them, or none when any is refused. */
export function useAddInboxDays(client: string) {
  const refresh = useRefresh(client)
  return useMutation({
    mutationFn: async (files: Schemas['NewInboxFile'][]) => {
      unwrap(
        await api.POST('/api/clients/{client}/setup/inbox', {
          params: { path: { client } },
          body: { files },
        }),
      )
    },
    onSettled: refresh,
  })
}

/**
 * Place later days pasted in the Brief's shape on dates: each file with its date and kind, what
 * is not saved from here, and why a file could not be saved where it is placed. Nothing is
 * written; it is a POST only because the days can be long.
 */
export function usePlaceDays(client: string) {
  return useMutation({
    mutationFn: async (text: string) =>
      unwrap(
        await api.POST('/api/clients/{client}/setup/inbox/place', {
          params: { path: { client } },
          body: { text },
        }),
      ),
  })
}

/**
 * A new Client from a Brief by code alone: its data split from the Brief word for word, empty
 * rules, identity and Skill, what could not be placed, and what to notice. An empty Brief is an
 * empty review. Nothing is written; it is a POST only because a Brief is long.
 */
export function useReviewBrief() {
  return useMutation({
    mutationFn: async (text: string) => unwrap(await api.POST('/api/briefs/review', { body: { text } })),
  })
}

/**
 * A new Client from a Brief with the Brief reader's (Claude's) proposal of its rules, identity and
 * Skill, what reading the Brief cost, and every part that fails as Create checks it. Nothing is
 * written. A model with no usable answer, or no Brief reader settings, is an error carrying its
 * reason.
 */
export function useProposeSetup() {
  return useMutation({
    mutationFn: async (text: string) => unwrap(await api.POST('/api/briefs/propose', { body: { text } })),
  })
}

/** Every part of a new Client that Create would refuse, checked as Create checks it; none when
 * Create would make it. Nothing is written. */
export function useCheckClient() {
  return useMutation({
    mutationFn: async (client: Schemas['NewClient']) => unwrap(await api.POST('/api/clients/check', { body: client })),
  })
}

/** A new Client the API refused, with every part that fails. Nothing was written. */
export class CreateRefusedError extends ApiError {
  readonly problems: Schemas['NewClientProblem'][]

  constructor(refusal: Schemas['CreateRefusal']) {
    super(422, refusal.detail)
    this.name = 'CreateRefusedError'
    this.problems = refusal.problems
  }
}

/**
 * Make a new Client folder from its parts. The API checks every part as a run reads its file;
 * a refusal is a `CreateRefusedError` naming each failing part. The Client list is read again,
 * so the new Client is in the switcher.
 */
export function useCreateClient() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (client: Schemas['NewClient']) => {
      const result = await api.POST('/api/clients', { body: client })
      if (result.response.status === 422 && result.error && 'problems' in result.error) {
        throw new CreateRefusedError(result.error)
      }
      return unwrap(result)
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: clientListQuery.queryKey }),
  })
}
