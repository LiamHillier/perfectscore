import type { Confirmation } from '@/components/ui/confirm-dialog'
import type { Schemas } from '@/lib/api/client'
import { longDate, plural, sentence, shortDate, time } from '@/lib/format'

/**
 * A Thread as the screen lays it out, worked out from one read of the Thread. Every line here
 * is composed from stored fields: no model writes text only for display.
 */

export type Thread = Schemas['Thread']
export type ThreadDraft = Schemas['ThreadDraft']
export type Draft = Schemas['Draft']
export type Message = Schemas['Message']
export type DraftStatus = Schemas['DraftStatus']
export type CheckResult = Schemas['CheckResult']

/** What a person did to a Draft on this screen, shown until they leave the page. */
export type Decided = { action: 'approved' } | { action: 'rejected' } | { action: 'refused'; reason: string }

/**
 * The Draft the Thread shows under its messages: the one waiting for approval, or else the last
 * one a person decided here, so the result stays on screen after approve or reject.
 */
export function shownDraft(
  thread: Thread,
  decided: ReadonlyMap<number, Decided>,
): ThreadDraft | undefined {
  return thread.drafts.findLast(
    (written) => written.draft.status === 'queued' || decided.has(written.draft.id),
  )
}

export type TimelineItem =
  | { kind: 'date'; key: string; label: string }
  | { kind: 'email'; key: string; message: Message; first: boolean; folded: boolean }
  | { kind: 'draft'; key: string; written: ThreadDraft; first: boolean }

/**
 * The Thread's messages in order under date markers, then the Draft shown. A Draft approved here
 * is shown as the Draft, with its result, not again as an email. Every email but the last thing
 * on the Thread is folded.
 */
export function timeline(thread: Thread, shown: ThreadDraft | undefined): TimelineItem[] {
  const firstEmail = thread.messages.find((message) => message.kind === 'email')
  const messages = thread.messages.filter(
    (message) => shown === undefined || message.draft_id !== shown.draft.id,
  )
  const items: TimelineItem[] = []
  let lastDate: string | undefined
  const dated = (date: string | undefined, key: string) => {
    if (date !== undefined && date !== lastDate) items.push({ kind: 'date', key, label: date })
    if (date !== undefined) lastDate = date
  }
  messages.forEach((message, index) => {
    dated(longDate(message.at), `date-${index}`)
    items.push({
      kind: 'email',
      key: `message-${index}`,
      message,
      first: message === firstEmail,
      folded: index < messages.length - 1 || shown !== undefined,
    })
  })
  if (shown !== undefined) {
    dated(shown.run_date ? longDate(shown.run_date) : undefined, 'date-draft')
    items.push({
      kind: 'draft',
      key: `draft-${shown.draft.id}`,
      written: shown,
      first: messages.every((message) => message.kind !== 'email'),
    })
  }
  return items
}

/** An email's paragraphs. Code appends the unsubscribe line last, as its own paragraph. */
export function paragraphs(text: string): { lines: string[]; unsubscribe: boolean }[] {
  const blocks = text
    .replace(/\r\n/g, '\n')
    .split(/\n\s*\n/)
    .map((block) => block.trim())
    .filter(Boolean)
  return blocks.map((block, index) => ({
    lines: block.split('\n'),
    unsubscribe: index === blocks.length - 1 && blocks.length > 1,
  }))
}

/**
 * A Draft's text as a person edits it: the body, which they may change, and the unsubscribe line
 * code appends after a blank line, which they may not.
 */
export function editableParts(text: string): { body: string; unsubscribe: string } {
  const whole = text.replace(/\r\n/g, '\n').trimEnd()
  const at = whole.lastIndexOf('\n\n')
  if (at < 0) return { body: whole, unsubscribe: '' }
  return { body: whole.slice(0, at).trimEnd(), unsubscribe: whole.slice(at).trim() }
}

/** The start of a folded email, after its greeting, cut at a word near 200 characters. */
export function preview(text: string): string {
  const blocks = paragraphs(text).map((block) => block.lines.join(' '))
  const [greeting, ...rest] = blocks
  const body = (greeting !== undefined && greeting.length <= 24 && /,$/.test(greeting) ? rest : blocks).join(' ')
  if (body.length <= 200) return body
  const cut = body.slice(0, 200)
  return `${cut.slice(0, cut.lastIndexOf(' ') > 120 ? cut.lastIndexOf(' ') : 200).replace(/[\s,.;:]+$/, '')}…`
}

/** The Prospect the Thread is named by, whose fields describe the Business. */
function ownProspect(thread: Thread) {
  return (
    thread.prospects.find((each) => each.prospect.fields.id === thread.business.thread) ??
    thread.prospects[0]
  )
}

/** The email address the Thread writes to. */
export function threadAddress(thread: Thread): string | undefined {
  return ownProspect(thread)?.prospect.fields.email ?? thread.drafts[0]?.draft.recipient
}

/** The Business's details beside the Thread. A field the Client's list lacks is left out. */
export function businessDetails(thread: Thread): { label: string; value: string; mono?: boolean }[] {
  const fields = ownProspect(thread)?.prospect.fields ?? {}
  const firstEmail = thread.messages.find((message) => message.kind === 'email')
  const area = [fields.suburb, fields.postcode].filter((part) => part?.trim()).join(' ')
  const details: { label: string; value: string; mono?: boolean }[] = [
    { label: 'State', value: stateLine(thread.business.state, firstEmail?.at) },
  ]
  if (fields.type?.trim()) details.push({ label: 'Type', value: sentence(fields.type.trim()) })
  if (area) details.push({ label: 'Area', value: area })
  details.push({ label: 'Domain', value: thread.business.domain, mono: true })
  return details
}

function stateLine(state: string, contactedAt: string | undefined): string {
  if (state === 'contacted') return contactedAt ? `Contacted ${shortDate(contactedAt)}` : 'Contacted'
  if (state === 'claimed') return 'Claimed, not yet contacted'
  return sentence(state)
}

const OUTCOMES: Record<string, string> = {
  draft: 'drafted',
  skip: 'skipped',
  'hand off': 'handed to a person',
  eligible: 'eligible',
}

/** What happened to each of the Business's Prospects, one line each. */
export function prospectLines(thread: Thread): string[] {
  const own = ownProspect(thread)
  return thread.prospects.map((each) => {
    const id = each.prospect.fields.id ?? each.decision.item_id
    const list = `from the ${shortDate(each.run_date)} list`
    if (each === own) return `${id} ${thread.business.state}, ${list}`
    const outcome = OUTCOMES[each.decision.outcome] ?? each.decision.outcome
    return `${id} ${outcome}, ${list}: ${each.decision.reason}`
  })
}

/** The three lines beside a Draft: why it was drafted, what it was checked against, and what
 * it was written from. Only what is stored is shown. A Draft with a failed check has no lines:
 * a failed check is never folded into them (ticket 13 shows it in full). A Draft a person edited
 * says so: its code checks ran on the edit, and the Reviewer's verdict is on the Writer's text. */
export function draftLines(written: ThreadDraft): {
  why: string | null
  checked: string
  facts: string[]
  writtenFrom: string
} | null {
  const { checks, facts_used: facts, edited_at: editedAt } = written.draft
  if (written.draft.status === 'failed' || checks.some((check) => !check.passed)) return null
  const fromFacts = facts.length === 0 ? 'No Facts' : plural(facts.length, 'Fact')
  return {
    why: written.reason,
    checked: checkedLine(checks, Boolean(editedAt)),
    facts,
    writtenFrom: editedAt
      ? `${fromFacts}, then edited by a person on ${shortDate(editedAt)}, ${time(editedAt)}`
      : fromFacts,
  }
}

/** The name the Reviewer's verdict carries among a Draft's checks; the others are code checks. */
const REVIEWER = 'Reviewer'

/** What a Draft passed, from its stored check results: "Passed 4 code checks and the Reviewer",
 * or for an edited Draft "Passed 4 code checks on the edit; the Reviewer passed the Writer's
 * version". */
function checkedLine(checks: readonly CheckResult[], edited: boolean): string {
  const code = checks.filter((check) => check.name !== REVIEWER).length
  const reviewed = checks.length > code
  if (edited) {
    const onTheEdit = `Passed ${plural(code, 'code check')} on the edit`
    return reviewed ? `${onTheEdit}; the Reviewer passed the Writer's version` : onTheEdit
  }
  if (code === 0) return reviewed ? 'Passed the Reviewer' : 'No check results are stored for this Draft'
  return `Passed ${plural(code, 'code check')}${reviewed ? ' and the Reviewer' : ''}`
}

/** The status pill on a Draft card. */
export function draftStatus(status: DraftStatus): { label: string; tone: 'green' | 'neutral' | 'red' } {
  switch (status) {
    case 'queued':
      return { label: 'Draft waiting for approval', tone: 'green' }
    case 'approved':
      return { label: 'Approved · in the Outbox', tone: 'neutral' }
    case 'rejected':
      return { label: 'Rejected', tone: 'red' }
    default:
      return { label: sentence(status), tone: 'neutral' }
  }
}

/**
 * What approving or rejecting a waiting Draft asks first, naming its Business. Approving a first
 * email is what makes the Business Contacted; a reply's Business is Contacted already.
 */
export function draftConfirmation(
  action: 'approved' | 'rejected',
  draft: Draft,
  first: boolean,
): Confirmation {
  const what = `the ${first ? 'first email' : 'reply'} to ${draft.business}`
  if (action === 'rejected') {
    return {
      title: `Reject ${what}?`,
      description: 'Nothing is written to the Outbox, and this Draft can never be approved.',
      confirmLabel: 'Reject',
    }
  }
  return {
    title: `Approve ${what}?`,
    description: first
      ? `It is written to the Outbox file and ${draft.business} becomes Contacted. Nothing is sent.`
      : 'It is written to the Outbox file and added to this Thread. Nothing is sent.',
    confirmLabel: 'Approve',
  }
}
