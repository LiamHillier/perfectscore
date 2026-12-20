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
export type HandOff = Schemas['HandOff']
export type Stop = Schemas['Suppression']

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
  | { kind: 'email'; key: string; message: Message; first: boolean; folded: boolean; marks: string[] }
  | { kind: 'draft'; key: string; written: ThreadDraft; first: boolean }
  | { kind: 'earlier'; key: string; written: ThreadDraft; first: boolean }
  | { kind: 'failed'; key: string; draft: Draft; first: boolean }
  | { kind: 'handoff'; key: string; handOff: HandOff; state: HandOffState; failedAbove: boolean; marked: boolean }
  | { kind: 'stop'; key: string; stop: Stop }

/**
 * Where a Hand-off stands: open and waiting for an answer, answered by a Draft written from its
 * Guidance that waits for approval, or resolved.
 */
export type HandOffState = 'open' | 'answered' | 'resolved'

/** The Hand-offs a Draft waiting on the Thread was written from. */
function answeredHandOffs(thread: Thread): Set<number> {
  return new Set(
    thread.drafts
      .filter((written) => written.draft.status === 'queued')
      .flatMap((written) => written.draft.guidance.map((given) => given.handoff_id)),
  )
}

export function handOffState(thread: Thread, handOff: HandOff): HandOffState {
  if (handOff.status === 'resolved') return 'resolved'
  return answeredHandOffs(thread).has(handOff.id) ? 'answered' : 'open'
}

/**
 * The failed Draft an open Hand-off shows above it in full: the one written from its last
 * Guidance if that failed, or else the one that failed in the run and opened it.
 */
export function failedDraftOf(handOff: HandOff): Draft | undefined {
  if (handOff.guidance_failure && handOff.guidance_draft?.status === 'failed') {
    return handOff.guidance_draft
  }
  return handOff.draft?.status === 'failed' ? handOff.draft : undefined
}

/** When a reply named by an item id ("{thread} 2026-12-21T13:20+10:00", maybe with " #2") came. */
function receivedAt(itemId: string): number | undefined {
  const at = Date.parse(itemId.slice(itemId.indexOf(' ') + 1).replace(/ #\d+$/, ''))
  return Number.isNaN(at) ? undefined : at
}

/** The index of the reply an item id names among `messages`, or -1. */
function replyIndex(messages: Message[], itemId: string | undefined): number {
  const at = itemId === undefined ? undefined : receivedAt(itemId)
  if (at === undefined) return -1
  return messages.findIndex((message) => message.kind === 'reply' && Date.parse(message.at) === at)
}

/** The words of a Hand-off's question to mark in its reply: only when found there word for word. */
function markIn(message: Message, handOff: HandOff): string | undefined {
  const quote = handOff.question?.quote.trim()
  return quote && message.text.includes(quote) ? quote : undefined
}

/**
 * The Thread's messages in order under date markers, each reply followed by the Stop it caused
 * and the Hand-offs it opened, a failed Draft above its Hand-off; then any Hand-off not opened by
 * a reply, and the Draft shown. A Draft approved here is shown as the Draft, with its result, not
 * again as an email. Earlier Drafts that never went out (withdrawn, rejected or failed) sit where
 * they were written, folded. Every email but the last thing on the Thread is folded; a reply is
 * never folded.
 */
export function timeline(
  thread: Thread,
  shown: ThreadDraft | undefined,
  runDates: ReadonlyMap<number, string> = new Map(),
): TimelineItem[] {
  const firstEmail = thread.messages.find((message) => message.kind === 'email')
  const messages = thread.messages.filter(
    (message) => shown === undefined || message.draft_id !== shown.draft.id,
  )
  const states = new Map(thread.handoffs.map((handOff) => [handOff.id, handOffState(thread, handOff)]))
  const inFull = new Map<number, Draft>()
  for (const handOff of thread.handoffs) {
    const failed = states.get(handOff.id) === 'open' ? failedDraftOf(handOff) : undefined
    if (failed !== undefined) inFull.set(handOff.id, failed)
  }
  const shownInFull = new Set([...inFull.values()].map((draft) => draft.id))
  const earlier = thread.drafts
    .filter(
      ({ draft }) =>
        (draft.status === 'withdrawn' || draft.status === 'rejected' || draft.status === 'failed') &&
        draft.id !== shown?.draft.id &&
        !shownInFull.has(draft.id),
    )
    .sort((a, b) => a.draft.id - b.draft.id)

  const afterReply = new Map<number, HandOff[]>()
  const unplaced: HandOff[] = []
  for (const handOff of thread.handoffs) {
    const index = replyIndex(messages, handOff.question?.reply ?? handOff.item_id)
    if (handOff.item_kind === 'reply' && index >= 0) {
      afterReply.set(index, [...(afterReply.get(index) ?? []), handOff])
    } else unplaced.push(handOff)
  }
  const stop = thread.stop ?? undefined
  const stopAt = stop === undefined ? -1 : replyIndex(messages, stop.reply)

  const items: TimelineItem[] = []
  let lastDate: string | undefined
  let emailed = false
  const dated = (date: string | null | undefined, key: string) => {
    const label = date ? longDate(date) : undefined
    if (label !== undefined && label !== lastDate) items.push({ kind: 'date', key, label })
    if (label !== undefined) lastDate = label
  }
  const putEarlier = (written: ThreadDraft) => {
    dated(written.run_date ?? written.draft.written_at, `date-earlier-${written.draft.id}`)
    items.push({ kind: 'earlier', key: `earlier-${written.draft.id}`, written, first: !emailed })
  }
  const putHandOff = (handOff: HandOff, marked: boolean) => {
    const runDate = handOff.run_id === null ? undefined : runDates.get(handOff.run_id)
    dated(runDate, `date-handoff-${handOff.id}`)
    const failed = inFull.get(handOff.id)
    if (failed !== undefined) {
      items.push({ kind: 'failed', key: `failed-${failed.id}`, draft: failed, first: !emailed })
    }
    items.push({
      kind: 'handoff',
      key: `handoff-${handOff.id}`,
      handOff,
      state: states.get(handOff.id) ?? 'open',
      failedAbove: failed !== undefined,
      marked,
    })
  }

  messages.forEach((message, index) => {
    if (message.kind === 'email' && message.draft_id != null) {
      while (earlier[0] !== undefined && earlier[0].draft.id < message.draft_id) {
        putEarlier(earlier.shift()!)
      }
    }
    const opened = afterReply.get(index) ?? []
    const marks = opened
      .filter((handOff) => states.get(handOff.id) !== 'resolved')
      .map((handOff) => markIn(message, handOff))
      .filter((quote): quote is string => quote !== undefined)
    dated(message.at, `date-${index}`)
    items.push({
      kind: 'email',
      key: `message-${index}`,
      message,
      first: message === firstEmail,
      folded: message.kind === 'email' && (index < messages.length - 1 || shown !== undefined),
      marks,
    })
    if (message.kind === 'email') emailed = true
    if (stop !== undefined && (stopAt === index || (stopAt < 0 && index === messages.length - 1))) {
      items.push({ kind: 'stop', key: 'stop', stop })
    }
    for (const handOff of opened) putHandOff(handOff, markIn(message, handOff) !== undefined)
  })
  earlier.forEach(putEarlier)
  for (const handOff of unplaced) putHandOff(handOff, false)
  if (shown !== undefined) {
    dated(shown.run_date ?? shown.draft.written_at, 'date-draft')
    items.push({
      kind: 'draft',
      key: `draft-${shown.draft.id}`,
      written: shown,
      first: messages.every((message) => message.kind !== 'email'),
    })
  }
  return items
}

/** An email's paragraphs. Code appends the unsubscribe line last, as its own paragraph; a reply
 * the Business sent has none (`ours` false). */
export function paragraphs(text: string, ours = true): { lines: string[]; unsubscribe: boolean }[] {
  const blocks = text
    .replace(/\r\n/g, '\n')
    .split(/\n\s*\n/)
    .map((block) => block.trim())
    .filter(Boolean)
  return blocks.map((block, index) => ({
    lines: block.split('\n'),
    unsubscribe: ours && index === blocks.length - 1 && blocks.length > 1,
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
    { label: 'State', value: stateLine(thread.business.state, firstEmail?.at, thread.stop?.suppressed_on) },
  ]
  if (fields.type?.trim()) details.push({ label: 'Type', value: sentence(fields.type.trim()) })
  if (area) details.push({ label: 'Area', value: area })
  if (thread.business.domain) details.push({ label: 'Domain', value: thread.business.domain, mono: true })
  return details
}

function stateLine(state: string, contactedAt: string | undefined, suppressedOn: string | undefined): string {
  if (state === 'contacted') return contactedAt ? `Contacted ${shortDate(contactedAt)}` : 'Contacted'
  if (state === 'suppressed' && suppressedOn) return `Suppressed ${shortDate(suppressedOn)}`
  if (state === 'claimed') return 'Claimed, not yet contacted'
  if (state === 'new') return 'New, not yet drafted for'
  return sentence(state)
}

const OUTCOMES: Record<string, string> = {
  draft: 'drafted',
  skip: 'skipped',
  'hand off': 'handed to a person',
  deferred: 'deferred',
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
 * a failed check is never folded into them; the Thread shows it in full. A Draft a person edited
 * says so: its code checks ran on the edit, and the Reviewer's verdict is on the Writer's text.
 * A Draft written from Guidance names it. */
export function draftLines(
  written: ThreadDraft,
  first = false,
): {
  why: string | null
  checked: string
  facts: string[]
  writtenFrom: string
} | null {
  const { checks, facts_used: facts, edited_at: editedAt, guidance } = written.draft
  if (written.draft.status === 'failed' || checks.some((check) => !check.passed)) return null
  const guided = guidance.length > 0
  let from = facts.length === 0 ? 'No Facts' : plural(facts.length, 'Fact')
  if (guided) from = facts.length === 0 ? 'Your Guidance' : `${from} and your Guidance`
  return {
    why:
      written.reason ??
      (guided ? `You answered the Hand-off, so ${first ? 'a first email' : 'a reply'} was drafted` : null),
    checked: checkedLine(checks, Boolean(editedAt)),
    facts,
    writtenFrom: editedAt
      ? `${from}, then edited by a person on ${shortDate(editedAt)}, ${time(editedAt)}`
      : guided && facts.length === 0
        ? 'Your Guidance. No Facts were needed.'
        : from,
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

/** The check a failed Draft failed first, named as a person reads it, with its reason. */
export function failure(draft: Draft): { check: string; reason: string } | undefined {
  const failed = draft.checks.find((check) => !check.passed)
  if (failed === undefined) return undefined
  return {
    check: failed.name === REVIEWER ? 'the Reviewer' : `the ${failed.name} check`,
    reason: failed.reason,
  }
}

/** A Draft is waiting on the Thread, other than one written from this Hand-off's Guidance. */
function waitingDraft(thread: Thread): Draft | undefined {
  return thread.drafts.find((written) => written.draft.status === 'queued')?.draft
}

/** "Asks for a call" -> "asks for a call"; a name or an acronym keeps its capital. */
function lowerFirst(text: string): string {
  return /^[A-Z][a-z]/.test(text) ? text.charAt(0).toLowerCase() + text.slice(1) : text
}

/** What the actions on an open Hand-off do, with the line above them that says so. */
export interface HandOffAction {
  /** The first action's label, or null when nothing can be drafted here and it can only close. */
  label: string | null
  /** The design draws the first action outlined when a Draft below is the main action. */
  outlined: boolean
  helper: string
}

/** The first action and the line above the actions, from where the Thread stands now. */
export function handOffAction(thread: Thread, handOff: HandOff): HandOffAction {
  const { business } = thread
  const close = 'Write what you did about it and close this without an email.'
  if (business.state === 'suppressed') {
    return { label: null, outlined: false, helper: `${business.name} is Suppressed, so nothing can be drafted. ${close}` }
  }
  if (business.state === 'new' && handOff.item_kind !== 'prospect') {
    return { label: null, outlined: false, helper: `There is no Thread ${handOff.thread} to draft in. ${close}` }
  }
  if (waitingDraft(thread) !== undefined) {
    return {
      label: 'Rewrite the Draft with this',
      outlined: true,
      helper:
        'Answer it and the Draft below is rewritten to include your answer, so they get one email. The new Draft is checked like any other. Or close this without an email, and the Draft below stays as it is.',
    }
  }
  if (failedDraftOf(handOff) !== undefined) {
    return {
      label: 'Draft again from this',
      outlined: false,
      helper:
        'Say what to change and a new Draft is written from the Fact sheet, this Thread and your answer. It is checked again and, if it passes, waits here for your approval. Or close this without an email.',
    }
  }
  if (handOff.item_kind === 'prospect' && !thread.messages.some((message) => message.kind === 'email')) {
    return {
      label: 'Draft the first email from this',
      outlined: false,
      helper:
        'Answer it and a first email is drafted from the Fact sheet, the Prospect and your answer. It is checked like any Draft and waits here for your approval. Or close this without an email.',
    }
  }
  return {
    label: 'Draft a reply from this',
    outlined: false,
    helper:
      'Answer it and a reply is drafted from the Fact sheet, this Thread and your answer. It is checked like any Draft and waits here for your approval. Or close this without an email.',
  }
}

/** The Hand-off topic it is on, if any. */
function topicOf(handOff: HandOff): string | undefined {
  return handOff.question?.topic ?? undefined
}

/** Why a Hand-off came to a person, in one sentence, from its cause and what is stored on it. */
export function handOffExplanation(
  thread: Thread,
  handOff: HandOff,
  { marked, failedAbove }: { marked: boolean; failedAbove: boolean },
): string {
  const topic = topicOf(handOff)
  let why: string
  if (topic) why = `${sentence(topic)} is a listed Hand-off topic, so it always comes to a person.`
  else {
    switch (handOff.cause) {
      case 'uncovered question':
        why = `${marked ? 'The highlighted question' : 'Their question'} is not answered by the Fact sheet, so it came to a person.`
        break
      case 'draft check':
      case 'reviewer':
        why = failedAbove
          ? 'The Draft above was stopped before the Approval queue, so it came to a person.'
          : 'A Draft written for this failed a check, so it came to a person.'
        break
      case 'decider unsure':
        why =
          handOff.item_kind === 'prospect'
            ? 'The Decider could not tell whether this Prospect fits, so it came to a person.'
            : 'The Decider could not tell how to answer this, so it came to a person.'
        break
      case 'unknown thread':
        why = 'The reply names a Thread that does not exist, so it came to a person.'
        break
      case 'suppressed sender':
        why = 'The sender is Suppressed, so nothing more is written to them.'
        break
      case 'agent':
        why = 'Another agent passed this to a person.'
        break
      default:
        why = 'It came to a person.'
    }
  }
  if (failedAbove || handOff.cause === 'unknown thread' || handOff.cause === 'suppressed sender') {
    return why
  }
  // A Draft written for the same reply answered its other questions: say so, and say which.
  const reply = handOff.question?.reply ?? handOff.item_id
  const answering = thread.drafts
    .map((written) => written.draft)
    .filter((draft) => draft.status === 'queued' || draft.status === 'approved')
    .findLast((draft) => draft.answers.some((question) => question.reply === reply))
  if (answering !== undefined) {
    const n = answering.answers.length
    const others = `the other ${n === 1 ? 'question' : `${n} questions`}`
    return answering.status === 'queued'
      ? `${why} The Draft below answers ${others}.`
      : `${why} The reply approved for it answers ${others}, not this one.`
  }
  if (waitingDraft(thread) !== undefined) return why
  return `${why} Nothing was drafted, so nothing has been promised.`
}

/** The "Why" beside a Hand-off. */
export function handOffWhy(handOff: HandOff): string {
  const topic = topicOf(handOff)
  if (topic) return `${sentence(topic)} is a listed Hand-off topic`
  switch (handOff.cause) {
    case 'draft check':
    case 'reviewer':
      return 'A Draft that fails a check goes to a person'
    case 'uncovered question':
      return 'The Fact sheet does not answer the question'
    case 'hand-off topic':
      return 'It is on a listed Hand-off topic'
    case 'decider unsure':
      return 'The Decider was unsure'
    case 'unknown thread':
      return 'The reply names a Thread that does not exist'
    case 'suppressed sender':
      return 'The sender is Suppressed'
    case 'agent':
      return 'Another agent asked for a person'
  }
}

/** Who opened a Hand-off: the run, by its date, or another agent. */
export function openedBy(handOff: HandOff, runDates: ReadonlyMap<number, string>): string {
  if (handOff.run_id === null) return 'Another agent'
  const date = runDates.get(handOff.run_id)
  return date ? `The run of ${longDate(date)}` : `Run ${handOff.run_id}`
}

/** What closing a Hand-off without an email asks first. A closed Hand-off cannot be reopened. */
export function closeConfirmation(thread: Thread, handOff: HandOff): Confirmation {
  const stays = waitingDraft(thread) ? ' The Draft below stays as it is.' : ''
  return {
    title: 'Close this Hand-off without an email?',
    description: `No email is drafted for ${handOff.business}. The Hand-off is resolved with your note and cannot be reopened.${stays}`,
    confirmLabel: 'Close without an email',
  }
}

/** A resolved Hand-off's line, and what it was closed with: a person's note, or the Guidance
 * whose Draft was approved. */
export function resolvedLines(handOff: HandOff): { line: string; label: string; text: string | null } {
  const summary = lowerFirst(handOff.summary)
  if (handOff.guidance_draft?.status === 'approved') {
    return {
      line: `Hand-off answered with your Guidance: ${summary}`,
      label: 'Your Guidance',
      text: handOff.note ?? handOff.guidance ?? null,
    }
  }
  return { line: `Hand-off closed without an email: ${summary}`, label: 'Your note', text: handOff.note ?? null }
}
