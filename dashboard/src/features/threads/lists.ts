import type { Confirmation } from '@/components/ui/confirm-dialog'
import type { Schemas } from '@/lib/api/client'
import { plural } from '@/lib/format'

/**
 * The Threads list and its filters, worked out from one read of the Threads and one of the
 * Outbox. Ticket 13 adds the Hand-offs filter and counts an open Hand-off as needing a person.
 */

export type ThreadRow = Schemas['ThreadSummary']
export type OutboxEntry = Schemas['OutboxEntry']

export const FILTERS = [
  { key: 'needs', label: 'Needs you' },
  { key: 'queue', label: 'Approval queue' },
  { key: 'outbox', label: 'Outbox' },
  { key: 'all', label: 'All' },
] as const

export type Filter = (typeof FILTERS)[number]['key']

export const DEFAULT_FILTER: Filter = 'needs'

export function isFilter(value: unknown): value is Filter {
  return FILTERS.some((filter) => filter.key === value)
}

/** A Draft waits for approval on the Thread. */
export function hasDraftWaiting(row: ThreadRow): boolean {
  return row.waiting_draft !== null
}

/** Something on the Thread needs a person: until ticket 13, a Draft waiting. */
export function needsYou(row: ThreadRow): boolean {
  return hasDraftWaiting(row)
}

/** The Threads a filter shows, in list order. The Outbox filter lists emails, not Threads. */
export function threadsIn(filter: Exclude<Filter, 'outbox'>, rows: ThreadRow[]): ThreadRow[] {
  switch (filter) {
    case 'needs':
      return rows.filter(needsYou)
    case 'queue':
      return rows.filter(hasDraftWaiting)
    case 'all':
      return rows
  }
}

/** How many rows each filter shows. */
export function countsOf(rows: ThreadRow[], outbox: OutboxEntry[]): Record<Filter, number> {
  return {
    needs: threadsIn('needs', rows).length,
    queue: threadsIn('queue', rows).length,
    outbox: outbox.length,
    all: rows.length,
  }
}

/** The Thread each row of a filter opens, in list order. */
export function threadNamesIn(filter: Filter, rows: ThreadRow[], outbox: OutboxEntry[]): string[] {
  if (filter === 'outbox') return outbox.map((entry) => entry.thread)
  return threadsIn(filter, rows).map((row) => row.business.thread)
}

/** The line under the heading, which says what the filter holds. */
export function subtitle(filter: Filter, counts: Record<Filter, number>): string {
  switch (filter) {
    case 'needs': {
      if (counts.needs === 0) return 'Nothing needs you right now'
      const waiting = [counts.queue > 0 ? `${plural(counts.queue, 'Draft')} to approve` : null]
      return `${counts.needs} ${counts.needs === 1 ? 'needs' : 'need'} you: ${waiting.filter(Boolean).join(', ')}`
    }
    case 'queue':
      return `${plural(counts.queue, 'Draft')} waiting for approval`
    case 'outbox':
      return `${plural(counts.outbox, 'approved email')}, in the order approved. This is the Outbox file; nothing is sent from it.`
    case 'all':
      return 'Every Business with a message or a waiting Draft'
  }
}

/**
 * What Approve all asks first, with the number of Drafts it approves. Approving a first email
 * (its Business is Claimed) is what makes the Business Contacted.
 */
export function approveAllConfirmation(rows: ThreadRow[]): Confirmation {
  const waiting = rows.filter(hasDraftWaiting)
  const count = waiting.length
  const firsts = waiting.filter((row) => row.business.state === 'claimed').length
  const each = count === 1 ? 'It is' : 'Each is'
  const description =
    firsts === count
      ? `${each} written to the Outbox file and its Business becomes Contacted. Nothing is sent.`
      : firsts === 0
        ? `${each} written to the Outbox file and added to its Thread. Nothing is sent.`
        : `Each is written to the Outbox file and added to its Thread; the ${plural(firsts, 'Business', 'Businesses')} getting a first email ${firsts === 1 ? 'becomes' : 'become'} Contacted. Nothing is sent.`
  return {
    title: count === 1 ? 'Approve the one waiting Draft?' : `Approve all ${count} waiting Drafts?`,
    description,
    confirmLabel: count === 1 ? 'Approve' : `Approve all ${count}`,
  }
}

/** Each Outbox entry is a first email when it is the first one written for its Thread. */
export function outboxKinds(outbox: OutboxEntry[]): Map<number, 'First email' | 'Reply'> {
  const seen = new Set<string>()
  const kinds = new Map<number, 'First email' | 'Reply'>()
  for (const entry of outbox) {
    kinds.set(entry.draft_id, seen.has(entry.thread) ? 'Reply' : 'First email')
    seen.add(entry.thread)
  }
  return kinds
}

/** The line under a Business's name in the list, composed from what is stored. */
export function rowLine(row: ThreadRow): string {
  if (row.waiting_draft !== null) {
    return row.message_count === 0 ? 'First email to a new Prospect' : 'Reply drafted'
  }
  if (row.last_message?.kind === 'email') {
    return row.message_count === 1
      ? 'First email approved. No reply yet.'
      : 'Email approved. No reply yet.'
  }
  return ''
}
