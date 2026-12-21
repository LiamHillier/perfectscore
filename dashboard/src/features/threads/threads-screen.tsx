import { useSuspenseQuery } from '@tanstack/react-query'
import { useNavigate, useSearch } from '@tanstack/react-router'
import { useEffect, useState } from 'react'

import { Pane, Scroll } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Pill } from '@/components/ui/pill'
import { longDate, plural, time } from '@/lib/format'
import { clientQueries, useApproveAll, useClient } from '@/lib/queries'
import { cn } from '@/lib/utils'

import {
  approveAllConfirmation,
  countsOf,
  DEFAULT_FILTER,
  FILTERS,
  type Filter,
  outboxKinds,
  rowLine,
  rowPills,
  subtitle,
  threadNamesIn,
  threadsIn,
  type OutboxEntry,
  type ThreadRow,
} from './lists'
import type { Decided } from './thread'
import { ThreadView } from './thread-view'

/**
 * Threads: the one place a person works. The list of Businesses with its filters, and beside it
 * the Thread picked, with its waiting Draft and the actions on it.
 */
export function ThreadsScreen() {
  const client = useClient()
  const search = useSearch({ from: '/clients/$client/threads' })
  const navigate = useNavigate({ from: '/clients/$client/threads' })
  const rows = useSuspenseQuery(clientQueries.threads(client)).data
  const outbox = useSuspenseQuery(clientQueries.outbox(client)).data
  // What a person did to each Draft here, so the Thread shows the result after the lists move on.
  const [decided, setDecided] = useState<ReadonlyMap<number, Decided>>(new Map())

  const filter = search.filter ?? DEFAULT_FILTER
  const counts = countsOf(rows, outbox)
  const picked = search.thread ?? threadNamesIn(filter, rows, outbox)[0]

  // The address always names the Thread on screen, so it stays there when its row leaves the list
  // after an approval: the lists are read again before the approval's own callback runs.
  useEffect(() => {
    if (search.thread === undefined && picked !== undefined) {
      void navigate({ search: { filter, thread: picked }, replace: true })
    }
  }, [search.thread, picked, filter, navigate])

  const decide = (draftId: number, result: Decided) => {
    setDecided((before) => new Map(before).set(draftId, result))
  }

  const showFilter = (next: Filter) => {
    const names = threadNamesIn(next, rows, outbox)
    const keep = picked !== undefined && (names.includes(picked) || names.length === 0)
    void navigate({ search: { filter: next, thread: keep ? picked : names[0] } })
  }

  // The list and the Thread sit side by side and each scrolls on its own; the heading, filters
  // and Approve all stay in view around the list.
  return (
    <div className="flex min-h-0 flex-1 flex-col md:flex-row">
      <Pane className="border-b border-line bg-surface-alt md:flex-[1_1_300px] md:border-r md:border-b-0">
        <div className="px-6 pt-7 pb-4">
          <h1 className="serif m-0 text-34">Threads</h1>
          <p className="mt-1.5 mb-0 text-13 text-fg-muted">{subtitle(filter, counts)}</p>
        </div>
        <div role="group" aria-label="Show" className="flex flex-wrap gap-1.5 px-6 pb-4">
          {FILTERS.map(({ key, label }) => (
            <button
              key={key}
              type="button"
              aria-pressed={filter === key}
              aria-label={`${label}, ${counts[key]}`}
              onClick={() => showFilter(key)}
              className={cn(
                'inline-flex min-h-9 items-center gap-1.5 rounded-full border px-3 text-12 font-medium',
                filter === key
                  ? 'border-ink bg-ink text-white'
                  : 'border-line-control bg-white text-neutral-fg',
              )}
            >
              {label}
              <span
                className={cn(
                  'font-mono text-11',
                  filter === key ? 'text-sidebar-dim' : 'text-fg-muted',
                )}
              >
                {counts[key]}
              </span>
            </button>
          ))}
        </div>
        {/* A new filter's list shows from its top; picking a row leaves the list where it is. */}
        <Scroll key={filter}>
          {filter === 'outbox' ? (
            <OutboxRows outbox={outbox} picked={picked} />
          ) : (
            <ThreadRows rows={threadsIn(filter, rows)} filter={filter} picked={picked} />
          )}
          <div className="border-t border-line" />
        </Scroll>
        {(filter === 'needs' || filter === 'queue') && counts.queue > 0 && (
          <ApproveAll rows={rows} onApproved={decide} />
        )}
      </Pane>
      <Pane className="md:flex-[4_1_560px]">
        {picked === undefined ? (
          <p className="m-0 px-8 py-7 text-13 text-fg-muted">
            Pick a Thread to see its messages and anything waiting on it.
          </p>
        ) : (
          // A new key for each Thread, so the one picked shows from its top.
          <ThreadView key={picked} thread={picked} decided={decided} onDecided={decide} />
        )}
      </Pane>
    </div>
  )
}

const rowClass = (selected: boolean) =>
  cn(
    'flex w-full flex-col gap-1 border-0 border-t border-solid border-line px-6 py-3.5 text-left text-ink',
    selected ? 'bg-neutral-bg' : 'bg-transparent hover:bg-page',
  )

function Empty() {
  return (
    <p className="m-0 border-t border-line px-6 py-5 text-13 text-fg-muted">
      Nothing here right now. The next run may add more.
    </p>
  )
}

function ThreadRows({
  rows,
  filter,
  picked,
}: {
  rows: ThreadRow[]
  filter: Filter
  picked: string | undefined
}) {
  const navigate = useNavigate({ from: '/clients/$client/threads' })
  if (rows.length === 0) return <Empty />
  return (
    <ul aria-label="Threads" className="m-0 list-none p-0">
      {rows.map((row) => {
        const thread = row.business.thread
        return (
          <li key={thread}>
            <button
              type="button"
              aria-pressed={thread === picked}
              className={rowClass(thread === picked)}
              onClick={() => void navigate({ search: { filter, thread } })}
            >
              <span className="flex items-center justify-between gap-2">
                <span className="font-mono text-12 text-fg-muted">{thread}</span>
                <span className="flex flex-wrap justify-end gap-1">
                  <RowPills row={row} />
                </span>
              </span>
              <span className="text-14 leading-5 font-semibold">{row.business.name}</span>
              <span className="text-13 text-fg-muted">{rowLine(row)}</span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}

/** What is waiting on the Thread, or else where its Business stands. */
function RowPills({ row }: { row: ThreadRow }) {
  return rowPills(row).map((pill) => (
    <Pill key={pill.label} tone={pill.tone}>
      {pill.label}
    </Pill>
  ))
}

function OutboxRows({ outbox, picked }: { outbox: OutboxEntry[]; picked: string | undefined }) {
  const navigate = useNavigate({ from: '/clients/$client/threads' })
  const kinds = outboxKinds(outbox)
  if (outbox.length === 0) return <Empty />
  return (
    <ul aria-label="Outbox" className="m-0 list-none p-0">
      {outbox.map((entry) => (
        <li key={entry.draft_id}>
          <button
            type="button"
            aria-pressed={entry.thread === picked}
            className={rowClass(entry.thread === picked)}
            onClick={() => void navigate({ search: { filter: 'outbox', thread: entry.thread } })}
          >
            <span className="flex items-center justify-between gap-2">
              <span className="font-mono text-12 text-fg-muted">{entry.thread}</span>
              <Pill tone="neutral">{kinds.get(entry.draft_id)}</Pill>
            </span>
            <span className="text-14 leading-5 font-semibold">{entry.business}</span>
            <span className="text-13 text-fg-muted">
              To <span className="font-mono text-12">{entry.recipient}</span>: {entry.subject}
            </span>
            <span className="text-13 text-fg-muted">
              Approved {longDate(entry.approved_at)}, {time(entry.approved_at)}
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}

function ApproveAll({
  rows,
  onApproved,
}: {
  rows: ThreadRow[]
  onApproved: (draftId: number, result: Decided) => void
}) {
  const client = useClient()
  const approveAll = useApproveAll(client)
  // Approving cannot be undone, so it asks first.
  const [asking, setAsking] = useState(false)
  const result = approveAll.data
  const refused = result ? Object.entries(result.refused) : []
  const waiting = threadsIn('queue', rows).length
  return (
    <div className="mt-auto flex flex-col gap-2.5 border-t border-line px-6 pt-4 pb-6">
      <Button
        variant="secondary"
        className="w-full"
        disabled={approveAll.isPending}
        onClick={() => setAsking(true)}
      >
        Approve all waiting Drafts ({waiting})
      </Button>
      <ConfirmDialog
        open={asking}
        onOpenChange={setAsking}
        {...approveAllConfirmation(rows)}
        onConfirm={() =>
          approveAll.mutate(undefined, {
            onSuccess: (done) => {
              for (const entry of done.approved) onApproved(entry.draft_id, { action: 'approved' })
              for (const [draftId, reason] of Object.entries(done.refused))
                onApproved(Number(draftId), { action: 'refused', reason })
            },
          })
        }
      />
      {approveAll.error && (
        <p role="alert" className="m-0 text-13 text-danger-fg">
          {approveAll.error.message}
        </p>
      )}
      {refused.length > 0 && (
        // A long list of refusals scrolls on its own, so it never pushes the list out of view.
        <div
          role="alert"
          className="relative flex max-h-48 flex-col gap-1 overflow-y-auto rounded bg-danger-bg px-3.5 py-3"
        >
          <span className="text-12 font-medium text-danger-fg">
            {plural(refused.length, 'Draft was', 'Drafts were')} refused and{' '}
            {refused.length === 1 ? 'stays' : 'stay'} waiting
          </span>
          {refused.map(([draftId, reason]) => (
            <span key={draftId} className="text-13 text-danger-deep">
              Draft {draftId}: {reason}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}
