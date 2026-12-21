import type { Confirmation } from '@/components/ui/confirm-dialog'
import type { Schemas } from '@/lib/api/client'
import { plural, sentence } from '@/lib/format'

/**
 * The Threads list and its filters, worked out from one read of the Threads and one of the
 * Outbox. A Thread needs a person when a Draft waits on it or a Hand-off on it waits for an
 * answer.
 */

export type ThreadRow = Schemas['ThreadSummary']
export type OutboxEntry = Schemas['OutboxEntry']
export type HandOff = Schemas['HandOff']

export const FILTERS = [
  { key: 'needs', label: 'Needs you' },
  { key: 'queue', label: 'Approval queue' },
  { key: 'handoffs', label: 'Hand-offs' },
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

/**
 * The Thread's open Hand-offs that wait for an answer: those no waiting Draft was written from.
 * One answered with Guidance stays open until its Draft is approved, but needs nothing until then.
 */
export function handOffsToAnswer(row: ThreadRow): HandOff[] {
  const answered = new Set(row.waiting_draft?.guidance.map((given) => given.handoff_id) ?? [])
  return row.handoffs.filter((handOff) => handOff.status === 'open' && !answered.has(handOff.id))
}

/**
 * A follow-up is owed on an open Hand-off on a question from a reply an approved email answered:
 * that email told the Business a member of the team would follow up on it. It needs a person
 * until a follow-up is drafted from it and approved, or it is closed with a note. `answered` is
 * every reply an approved email on its Thread answered.
 */
export function followUpOwed(handOff: HandOff, answered: ReadonlySet<string>): boolean {
  const reply = handOff.question?.reply
  return handOff.status === 'open' && reply !== undefined && answered.has(reply)
}

/** Something on the Thread needs a person: a Draft waiting, or a Hand-off to answer. */
export function needsYou(row: ThreadRow): boolean {
  return hasDraftWaiting(row) || handOffsToAnswer(row).length > 0
}

/** The Threads a filter shows, in list order. The Outbox filter lists emails, not Threads. */
export function threadsIn(filter: Exclude<Filter, 'outbox'>, rows: ThreadRow[]): ThreadRow[] {
  switch (filter) {
    case 'needs':
      return rows.filter(needsYou)
    case 'queue':
      return rows.filter(hasDraftWaiting)
    case 'handoffs':
      return rows.filter((row) => handOffsToAnswer(row).length > 0)
    case 'all':
      return rows
  }
}

/** How many rows each filter shows. */
export function countsOf(rows: ThreadRow[], outbox: OutboxEntry[]): Record<Filter, number> {
  return {
    needs: threadsIn('needs', rows).length,
    queue: threadsIn('queue', rows).length,
    handoffs: threadsIn('handoffs', rows).length,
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
      const waiting = [
        counts.queue > 0 ? `${plural(counts.queue, 'Draft')} to approve` : null,
        counts.handoffs > 0 ? `${plural(counts.handoffs, 'Hand-off')} to answer` : null,
      ]
      return `${counts.needs} ${counts.needs === 1 ? 'needs' : 'need'} you: ${waiting.filter(Boolean).join(', ')}`
    }
    case 'queue':
      return `${plural(counts.queue, 'Draft')} waiting for approval`
    case 'handoffs':
      return counts.handoffs === 0
        ? 'No Hand-offs to answer right now'
        : `${plural(counts.handoffs, 'Hand-off')} to answer`
    case 'outbox':
      return `${plural(counts.outbox, 'approved email')}, in the order approved. This is the Outbox file; nothing is sent from it.`
    case 'all':
      return 'Every Business with a message, a waiting Draft or an open Hand-off'
  }
}

/**
 * What Approve all asks first, with the number of Drafts it approves. Approving a first email
 * is what makes its Business Contacted.
 */
export function approveAllConfirmation(rows: ThreadRow[]): Confirmation {
  const waiting = rows.filter(hasDraftWaiting)
  const count = waiting.length
  const firsts = waiting.filter((row) => row.waiting_draft?.kind === 'first email').length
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

/** The line under a Business's name in the list, composed from what is stored: a waiting Draft
 * and an approved email are named by the kind their Draft stored. */
export function rowLine(row: ThreadRow): string {
  const toAnswer = handOffsToAnswer(row)
  const waiting = row.waiting_draft
  if (waiting !== null) {
    const kind = sentence(waiting.kind)
    if (waiting.guidance.length > 0) return `${kind} drafted from your answer`
    const questions = toAnswer.filter((handOff) => handOff.question).length
    if (questions > 0) {
      const need = questions === 1 ? 'One question needs' : `${questions} questions need`
      return `${kind} drafted. ${need} your answer.`
    }
    if (toAnswer.length > 0) return `${kind} drafted. A Hand-off needs your answer.`
    return waiting.kind === 'first email' ? 'First email to a new Prospect' : `${kind} drafted`
  }
  if (toAnswer[0] !== undefined) return toAnswer[0].summary
  if (row.business.state === 'suppressed' && row.last_message?.kind === 'reply') {
    return 'Asked to be removed. No reply drafted.'
  }
  if (row.last_message?.kind === 'email') {
    return row.last_message.draft_kind === 'first email'
      ? 'First email approved. No reply yet.'
      : 'Email approved. No reply yet.'
  }
  return ''
}

export type Tone = 'neutral' | 'green' | 'amber' | 'red'

/** What a Hand-off's explanation can say about where it is shown. */
export interface HandOffSeen {
  /** Its question is highlighted in the reply above it. */
  marked: boolean
  /** The failed Draft it carries is shown in full above it. */
  failedAbove: boolean
}

const FAILED_CHECK = {
  pill: { label: 'Failed check', tone: 'red' },
  why: 'A Draft that fails a check goes to a person',
  explanation: (_: HandOff, { failedAbove }: HandOffSeen) =>
    failedAbove
      ? 'The Draft above was stopped before the Approval queue, so it came to a person.'
      : 'A Draft written for this failed a check, so it came to a person.',
} as const

/**
 * How each cause of a Hand-off is shown: the pill naming it (only a failed check, an uncovered
 * question and a Hand-off topic have a colour of their own in the design), the "Why" beside it,
 * and the sentence saying why it came to a person. One entry per cause, so tsc names a cause left
 * out.
 */
export const HAND_OFF_CAUSES: Record<
  Schemas['HandOffCause'],
  {
    pill: { label: string; tone: Tone }
    why: string
    explanation: (handOff: HandOff, seen: HandOffSeen) => string
  }
> = {
  'draft check': FAILED_CHECK,
  reviewer: FAILED_CHECK,
  'uncovered question': {
    pill: { label: 'Not in the Fact sheet', tone: 'amber' },
    why: 'The Fact sheet does not answer the question',
    explanation: (_, { marked }) =>
      `${marked ? 'The highlighted question' : 'Their question'} is not answered by the Fact sheet, so it came to a person.`,
  },
  'hand-off topic': {
    pill: { label: 'Hand-off topic', tone: 'amber' },
    why: 'It is on a listed Hand-off topic',
    explanation: () => 'It is on a listed Hand-off topic, so it always comes to a person.',
  },
  'decider unsure': {
    pill: { label: 'Decider unsure', tone: 'neutral' },
    why: 'The Decider was unsure',
    explanation: (handOff) =>
      handOff.item_kind === 'prospect'
        ? 'The Decider could not tell whether this Prospect fits, so it came to a person.'
        : 'The Decider could not tell how to answer this, so it came to a person.',
  },
  'unknown thread': {
    pill: { label: 'Unknown Thread', tone: 'neutral' },
    why: 'The reply names a Thread that does not exist',
    explanation: () => 'The reply names a Thread that does not exist, so it came to a person.',
  },
  'suppressed sender': {
    pill: { label: 'Suppressed sender', tone: 'neutral' },
    why: 'The sender is Suppressed',
    explanation: () => 'The sender is Suppressed, so nothing more is written to them.',
  },
  'nothing asked': {
    pill: { label: 'Nothing asked', tone: 'neutral' },
    why: 'The reply asks nothing to answer',
    explanation: () => 'The reply asks nothing the Fact sheet could answer, so it came to a person.',
  },
  agent: {
    pill: { label: 'From an agent', tone: 'neutral' },
    why: 'Another agent asked for a person',
    explanation: () => 'Another agent passed this to a person.',
  },
}

/**
 * The pill naming what a Hand-off is about: its Hand-off topic, or else what caused it. A
 * Hand-off a follow-up is owed on is named by that instead, in the list and in its Thread alike.
 */
export function handOffPill(handOff: HandOff, owed = false): { label: string; tone: Tone } {
  if (owed) return { label: 'Follow-up owed', tone: 'amber' }
  const topic = handOff.question?.topic
  if (topic) return { label: sentence(topic), tone: 'amber' }
  return HAND_OFF_CAUSES[handOff.cause].pill
}

/**
 * The pills on a row: a Draft waiting, or else where the Business stands when nothing on it
 * waits for an answer; then one for each Hand-off to answer, or a follow-up owed on it.
 */
export function rowPills(row: ThreadRow): { label: string; tone: Tone }[] {
  const toAnswer = handOffsToAnswer(row)
  const answered = new Set(row.answered_replies)
  const pills: { label: string; tone: Tone }[] = []
  if (row.waiting_draft !== null) pills.push({ label: 'Draft waiting', tone: 'green' })
  else if (toAnswer.length === 0) {
    const state = row.business.state
    pills.push({ label: sentence(state), tone: state === 'suppressed' ? 'red' : 'neutral' })
  }
  const seen = new Set<string>()
  for (const handOff of toAnswer) {
    const pill = handOffPill(handOff, followUpOwed(handOff, answered))
    if (!seen.has(pill.label)) pills.push(pill)
    seen.add(pill.label)
  }
  return pills
}
