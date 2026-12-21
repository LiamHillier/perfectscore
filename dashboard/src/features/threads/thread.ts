import type { Confirmation } from '@/components/ui/confirm-dialog'
import type { Schemas } from '@/lib/api/client'
import { isoDay, longDate, plural, sentence, shortDate, time } from '@/lib/format'
import { describingFields, fieldLabel, fieldValue } from '@/lib/prospect'

import { followUpOwed, HAND_OFF_CAUSES, type HandOffSeen } from './lists'

/**
 * A Thread as the screen lays it out, worked out from one read of the Thread. Every line here
 * is composed from stored fields: no model writes text only for display.
 */

export type Thread = Schemas['Thread']
export type ThreadDraft = Schemas['ThreadDraft']
export type Draft = Schemas['Draft']
export type DraftKind = Schemas['DraftKind']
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
  | { kind: 'email'; key: string; message: Message; folded: boolean; marks: string[] }
  | { kind: 'draft'; key: string; written: ThreadDraft }
  | { kind: 'earlier'; key: string; written: ThreadDraft }
  | { kind: 'failed'; key: string; draft: Draft }
  | { kind: 'handoff'; key: string; handOff: HandOff; state: HandOffState; failedAbove: boolean; marked: boolean }
  | { kind: 'stop'; key: string; stop: Stop }

/**
 * Where a Hand-off stands: open and waiting for an answer; a follow-up owed, when an approved
 * email told the Business a member of the team would follow up on it; answered by a Draft
 * written from its Guidance that waits for approval; or resolved.
 */
export type HandOffState = 'open' | 'follow-up owed' | 'answered' | 'resolved'

/** The Hand-offs a Draft waiting on the Thread was written from. */
function answeredHandOffs(thread: Thread): Set<number> {
  return new Set(
    thread.drafts
      .filter((written) => written.draft.status === 'queued')
      .flatMap((written) => written.draft.guidance.map((given) => given.handoff_id)),
  )
}

/**
 * The replies a Draft answers: each it answers a question from, and each that a Hand-off whose
 * Guidance it was written from is on. As the core drafts it, it tells the Business a member of
 * the team will follow up on every other open Hand-off on a question from one of them.
 */
function repliesAnswered(thread: Thread, draft: Draft): Set<string> {
  const onReply = new Map(thread.handoffs.map((handOff) => [handOff.id, handOff.question?.reply]))
  return new Set([
    ...draft.answers.map((question) => question.reply),
    ...draft.guidance.flatMap((given) => onReply.get(given.handoff_id) ?? []),
  ])
}

/** Every reply an approved email in the Thread answered, as the list of Threads carries them. */
export function answeredReplies(thread: Thread): Set<string> {
  return new Set(
    thread.drafts
      .filter((written) => written.draft.status === 'approved')
      .flatMap((written) => [...repliesAnswered(thread, written.draft)]),
  )
}

export function handOffState(thread: Thread, handOff: HandOff): HandOffState {
  if (handOff.status === 'resolved') return 'resolved'
  if (answeredHandOffs(thread).has(handOff.id)) return 'answered'
  return followUpOwed(handOff, answeredReplies(thread)) ? 'follow-up owed' : 'open'
}

/**
 * The first approved email that told the Business a member of the team would follow up on an
 * open Hand-off's question: the one a follow-up is owed for.
 */
export function promisedIn(thread: Thread, handOff: HandOff): Message | undefined {
  const reply = handOff.question?.reply
  if (handOff.status !== 'open' || reply === undefined) return undefined
  return thread.messages.find((message) => {
    const draft = thread.drafts.find((written) => written.draft.id === message.draft_id)?.draft
    return message.kind === 'email' && draft?.status === 'approved' && repliesAnswered(thread, draft).has(reply)
  })
}

/**
 * The open Hand-offs a waiting Draft leaves out: each on a question from a reply it answers, and
 * not one it was written from. Its email tells the Business a member of the team will follow up
 * on each, unless the Hand-off is answered first and the Draft rewritten to answer it too.
 */
export function leftOut(thread: Thread, draft: Draft): HandOff[] {
  const replies = repliesAnswered(thread, draft)
  const guided = new Set(draft.guidance.map((given) => given.handoff_id))
  return thread.handoffs.filter(
    (handOff) =>
      handOff.status === 'open' &&
      !guided.has(handOff.id) &&
      handOff.question != null &&
      replies.has(handOff.question.reply),
  )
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

/** The index among `messages` of the reply a Hand-off or a Stop names by its id, or -1. */
function replyIndex(messages: Message[], replyId: string): number {
  return messages.findIndex((message) => message.kind === 'reply' && message.reply_id === replyId)
}

/** The words of a Hand-off's question to mark in its reply: only when found there word for word. */
function markIn(message: Message, handOff: HandOff): string | undefined {
  const quote = handOff.question?.quote.trim()
  return quote && message.text.includes(quote) ? quote : undefined
}

/** The Thread as the screen lays it out: what happened, then what waits for a person. */
export interface Timeline {
  /** What happened, in order under date markers. */
  items: TimelineItem[]
  /** What waits for a person, under "Waiting for you": the open Hand-offs, then the Draft
   * waiting for approval. Empty when nothing waits. */
  waiting: TimelineItem[]
}

/**
 * The Thread's messages in order under date markers, each reply followed by the Stop it caused
 * and the Hand-offs on it that are resolved; then any resolved Hand-off not opened by a reply,
 * and a Draft decided here, with its result, not again as an email. Earlier Drafts that never
 * went out (withdrawn, rejected or failed) sit where they were written, folded. Every email but
 * the last thing on the Thread is folded; a reply is never folded. A Hand-off or a Stop is placed
 * after the reply it names by the reply's id; each card says what its email is from the kind its
 * Draft stored.
 *
 * What waits for a person is gathered apart, in `waiting`: every open Hand-off, in the order
 * placed, a failed Draft above its Hand-off; then the Draft waiting for approval. A date marker
 * is added only when the date moves on, never back: a Hand-off is dated by its run's date, which
 * the simulation sets, and an email by when it was approved, by the clock.
 */
export function timeline(
  thread: Thread,
  shown: ThreadDraft | undefined,
  runDates: ReadonlyMap<number, string> = new Map(),
  decided: ReadonlyMap<number, Decided> = new Map(),
): Timeline {
  const messages = thread.messages.filter(
    (message) => shown === undefined || message.draft_id !== shown.draft.id,
  )
  const states = new Map(thread.handoffs.map((handOff) => [handOff.id, handOffState(thread, handOff)]))
  const inFull = new Map<number, Draft>()
  for (const handOff of thread.handoffs) {
    const state = states.get(handOff.id)
    const failed = state === 'open' || state === 'follow-up owed' ? failedDraftOf(handOff) : undefined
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
  const waiting: TimelineItem[] = []
  let latestDay: string | undefined
  const dated = (date: string | null | undefined, key: string) => {
    if (!date) return
    const day = isoDay(date)
    if (latestDay !== undefined && day <= latestDay) return
    latestDay = day
    items.push({ kind: 'date', key, label: longDate(date) })
  }
  const putEarlier = (written: ThreadDraft) => {
    dated(written.run_date ?? written.draft.written_at, `date-earlier-${written.draft.id}`)
    items.push({ kind: 'earlier', key: `earlier-${written.draft.id}`, written })
  }
  const putHandOff = (handOff: HandOff, marked: boolean) => {
    const into = handOff.status === 'open' ? waiting : items
    if (into === items) {
      const runDate = handOff.run_id === null ? undefined : runDates.get(handOff.run_id)
      dated(runDate, `date-handoff-${handOff.id}`)
    }
    const failed = inFull.get(handOff.id)
    if (failed !== undefined) {
      into.push({ kind: 'failed', key: `failed-${failed.id}`, draft: failed })
    }
    into.push({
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
      folded: message.kind === 'email' && (index < messages.length - 1 || shown !== undefined),
      marks,
    })
    if (stop !== undefined && (stopAt === index || (stopAt < 0 && index === messages.length - 1))) {
      items.push({ kind: 'stop', key: 'stop', stop })
    }
    for (const handOff of opened) putHandOff(handOff, markIn(message, handOff) !== undefined)
  })
  earlier.forEach(putEarlier)
  for (const handOff of unplaced) putHandOff(handOff, false)
  if (shown !== undefined) {
    const draft = { kind: 'draft', key: `draft-${shown.draft.id}`, written: shown } as const
    const action = decided.get(shown.draft.id)?.action
    if (shown.draft.status === 'queued' && action !== 'approved' && action !== 'rejected') {
      waiting.push(draft)
    } else {
      const approvedAt = thread.messages.find((message) => message.draft_id === shown.draft.id)?.at
      dated(approvedAt ?? shown.run_date ?? shown.draft.written_at, 'date-draft')
      items.push(draft)
    }
  }
  return { items, waiting }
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
    thread.prospects.find((each) => each.decision.item_id === thread.business.thread) ??
    thread.prospects[0]
  )
}

/** The email address the Thread writes to. */
export function threadAddress(thread: Thread): string | undefined {
  return fieldValue(ownProspect(thread)?.fields ?? [], 'email') ?? thread.drafts[0]?.draft.recipient
}

/** The Business's details beside the Thread: its state, then each of the Client's own fields that
 * has a value, in the order its rules file maps them, then its domain. */
export function businessDetails(thread: Thread): { label: string; value: string; mono?: boolean }[] {
  // The first email approved in the Thread, whatever its kind, is when the Business was Contacted.
  const contacted = thread.messages.find((message) => message.kind === 'email')
  const details: { label: string; value: string; mono?: boolean }[] = [
    { label: 'State', value: stateLine(thread.business.state, contacted?.at, thread.stop?.suppressed_on) },
  ]
  for (const field of describingFields(ownProspect(thread)?.fields ?? [])) {
    details.push({ label: fieldLabel(field.name), value: field.value })
  }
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
    const id = each.decision.item_id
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
 * A Draft written from Guidance names it, and what kind of email it is. */
export function draftLines(written: ThreadDraft): {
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
      (guided ? `You answered the Hand-off, so a ${written.draft.kind} was drafted` : null),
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
 * What approving or rejecting a waiting Draft asks first, naming its kind and its Business.
 * Approving a first email is what makes the Business Contacted; a reply's or a Follow-up's
 * Business is Contacted already.
 */
export function draftConfirmation(action: 'approved' | 'rejected', draft: Draft): Confirmation {
  const first = draft.kind === 'first email'
  const what = `the ${draft.kind} to ${draft.business}`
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
  if (handOffState(thread, handOff) === 'follow-up owed') {
    return {
      label: 'Draft a reply from this',
      outlined: false,
      helper:
        'Answer it and the follow-up they were promised is drafted from the Fact sheet, this Thread and your answer. It is checked like any Draft and waits here for your approval. If they were answered another way, such as by phone, close this without an email.',
    }
  }
  // No Draft is written yet, so there is no stored kind to read: as the core decides, a
  // Prospect's Hand-off drafts a first email until an email has been approved in the Thread.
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

/** How many questions a Draft answers: from the Fact sheet, and from Guidance on a Hand-off on a
 * question. */
function questionsAnswered(thread: Thread, draft: Draft): number {
  const onQuestions = new Set(thread.handoffs.filter((handOff) => handOff.question).map((handOff) => handOff.id))
  return draft.answers.length + draft.guidance.filter((given) => onQuestions.has(given.handoff_id)).length
}

/** "a", "a and b", "a, b and c" */
function listed(names: string[]): string {
  return names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`
}

/**
 * Why a Hand-off came to a person, from its cause and what is stored on it; then what an email
 * in the Thread said about it. An approved one told the Business a member of the team would
 * follow up on it, so a follow-up is owed. A waiting Draft that answers the reply's other
 * questions says the same unless this is answered first, which rewrites it to answer them all.
 */
export function handOffExplanation(thread: Thread, handOff: HandOff, seen: HandOffSeen): string {
  const topic = topicOf(handOff)
  const why = topic
    ? `${sentence(topic)} is a listed Hand-off topic, so it always comes to a person.`
    : HAND_OFF_CAUSES[handOff.cause].explanation(handOff, seen)
  if (seen.failedAbove || handOff.cause === 'unknown thread' || handOff.cause === 'suppressed sender') {
    return why
  }
  const said = [why]
  const promised = promisedIn(thread, handOff)
  if (promised !== undefined) {
    const email = promised.draft_kind === 'follow-up' ? 'follow-up' : 'reply'
    said.push(`Your ${email} on ${shortDate(promised.at)} told them a team member will follow up on this.`)
  }
  const waiting = waitingDraft(thread)
  const left = waiting === undefined ? [] : leftOut(thread, waiting)
  if (waiting !== undefined && left.some((each) => each.id === handOff.id)) {
    const n = questionsAnswered(thread, waiting)
    const others = `the other ${n === 1 ? 'question' : `${n} questions`}`
    const all = left.length > 1 ? 'this as well' : n === 1 ? 'both' : `all ${n + 1}`
    said.push(`The Draft below answers ${others}. Answer this and the Draft is rewritten to answer ${all}.`)
  } else if (promised === undefined && waiting === undefined) {
    said.push('Nothing was drafted, so nothing has been promised.')
  }
  return said.join(' ')
}

/**
 * The line on a waiting Draft that leaves out a question on an open Hand-off: answering the
 * Hand-off first adds its answer to this email, and approving now means following it up apart.
 * Null when it leaves out none.
 */
export function leftOutLine(thread: Thread, draft: Draft): string | null {
  const left = draft.status === 'queued' ? leftOut(thread, draft) : []
  const [only] = left
  if (only === undefined) return null
  const named = (handOff: HandOff) => topicOf(handOff) ?? lowerFirst(handOff.summary)
  const onTopic = topicOf(only)
  const what =
    left.length > 1
      ? `${left.length} of their questions: ${listed(left.map(named))}`
      : onTopic
        ? `their question on ${onTopic}`
        : `one of their questions: ${named(only)}`
  const answer = left.length > 1 ? 'Answer each above' : 'Answer it above'
  return `This ${draft.kind} doesn't answer ${what}. ${answer} and it will be added to this email, or approve now and follow up separately.`
}

/** The "Why" beside a Hand-off. */
export function handOffWhy(handOff: HandOff): string {
  const topic = topicOf(handOff)
  if (topic) return `${sentence(topic)} is a listed Hand-off topic`
  return HAND_OFF_CAUSES[handOff.cause].why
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
