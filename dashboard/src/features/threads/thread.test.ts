import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { longDate } from '@/lib/format'
import { approvedEmail, PASSED_CHECKS as checks, receivedReply } from '@/test/threads'

import {
  handOffAction,
  handOffExplanation,
  handOffState,
  leftOutLine,
  type Thread,
  type TimelineItem,
  timeline,
} from './thread'

/**
 * B-01 as the person saw it: its reply asked three questions, a reply Draft answers two from the
 * Fact sheet, and referral fees, a Hand-off topic, went to a person. The runs are dated by the
 * simulation (Day 2 is 22 Dec); emails are dated by the clock when a person approved them, which
 * can be the day before.
 */

const replyId = 'B-01 2026-12-21T13:20+10:00'
const runDates = new Map([
  [1, '2026-12-21'],
  [2, '2026-12-22'],
])

const firstEmail: Schemas['Draft'] = {
  id: 1,
  thread: 'B-01',
  business: 'Gold Coast Prestige Cars',
  kind: 'first email',
  recipient: 'sales@gcprestige.example',
  subject: 'Introducing Perfect Score',
  text: 'Hello,\n\nI am writing from Perfect Score.\n\nReply "remove me" to stop.',
  facts_used: ['Who we are'],
  status: 'approved',
  checks,
  answers: [],
  guidance: [],
  usage: [],
}

function asked(summary: string, quote: string, topic: string | null = null): Schemas['Question'] {
  return { reply: replyId, summary, quote, facts: [], topic }
}

const reply = receivedReply(
  replyId,
  '2026-12-21T13:20:00+10:00',
  'What do you actually do for my customers who get declined, and how quickly can they be seen? Also, do you pay referral fees?',
)

const answer: Schemas['Draft'] = {
  ...firstEmail,
  id: 11,
  kind: 'reply',
  subject: 'Re: Introducing Perfect Score',
  text: 'Hello,\n\nWe offer a free credit file review.\n\nOn referral fees, a member of our team will follow up with you.\n\nReply "remove me" to stop.',
  status: 'queued',
  answers: [
    asked('What Perfect Score does for declined customers', 'What do you actually do for my customers who get declined'),
    asked('How quickly they can be seen', 'how quickly can they be seen?'),
  ],
}

const fees: Schemas['HandOff'] = {
  id: 3,
  thread: 'B-01',
  business: 'Gold Coast Prestige Cars',
  cause: 'hand-off topic',
  summary: 'Whether Perfect Score pays referral fees',
  status: 'open',
  run_id: 2,
  item_kind: 'reply',
  item_id: replyId,
  question: asked('Whether Perfect Score pays referral fees', 'do you pay referral fees?', 'referral fees'),
}

const FIRST_APPROVED = '2026-12-21T16:35:00+10:00'
const ANSWER_APPROVED = '2026-12-21T16:37:00+10:00'

function b01({
  drafts = [firstEmail, answer],
  messages = [approvedEmail(firstEmail, FIRST_APPROVED), reply],
  handoffs = [fees],
}: { drafts?: Schemas['Draft'][]; messages?: Schemas['Message'][]; handoffs?: Schemas['HandOff'][] } = {}): Thread {
  return {
    business: { domain: 'gcprestige.example', name: 'Gold Coast Prestige Cars', thread: 'B-01', state: 'contacted' },
    messages,
    drafts: drafts.map((draft) => ({
      draft,
      run_date: draft.kind === 'first email' ? '2026-12-21' : '2026-12-22',
      reason: null,
      body: draft.text,
    })),
    prospects: [],
    handoffs,
    stop: null,
    unsubscribe_line: '',
  }
}

/** B-01 once its reply Draft was approved, by the clock on 21 Dec. */
function approved(handoffs = [fees]): Thread {
  const sent = { ...answer, status: 'approved' as const }
  return b01({
    drafts: [firstEmail, sent],
    messages: [approvedEmail(firstEmail, FIRST_APPROVED), reply, approvedEmail(sent, ANSWER_APPROVED)],
    handoffs,
  })
}

/** Each item by what it is, a date marker by its label. */
function shape(items: TimelineItem[]): string[] {
  return items.map((item) => {
    switch (item.kind) {
      case 'date':
        return item.label
      case 'email':
        return item.message.kind === 'reply' ? 'their reply' : `our ${item.message.draft_kind}`
      case 'handoff':
        return `Hand-off ${item.handOff.id}, ${item.state}`
      case 'draft':
        return `Draft ${item.written.draft.id}, ${item.written.draft.status}`
      default:
        return item.kind
    }
  })
}

const waitingDraft = (thread: Thread) => thread.drafts.find((written) => written.draft.status === 'queued')

test('Date markers only move forward: an email approved by the clock before a run date it follows gets no marker of its own', () => {
  // Referral fees was closed with a note. It stays where it happened, dated by its run (22 Dec),
  // and the reply approved on 21 Dec comes after it with no second "21 Dec" marker.
  const closed = { ...fees, status: 'resolved' as const, note: 'Rang them: we pay none.' }
  const later = receivedReply('B-01 2026-12-23T14:00+10:00', '2026-12-23T14:00:00+10:00', 'Thanks, all clear.')
  const thread = approved([closed])
  thread.messages.push(later)

  const { items, waiting } = timeline(thread, undefined, runDates)

  expect(shape(items)).toEqual([
    longDate(FIRST_APPROVED),
    'our first email',
    'their reply',
    '22 Dec 2026',
    'Hand-off 3, resolved',
    'our reply',
    '23 Dec 2026',
    'their reply',
  ])
  expect(waiting).toEqual([])
})

test('What waits for a person is gathered below the Thread: the open Hand-off, then the Draft waiting, with no date markers', () => {
  const thread = b01()

  const { items, waiting } = timeline(thread, waitingDraft(thread), runDates)

  expect(shape(items)).toEqual([longDate(FIRST_APPROVED), 'our first email', 'their reply'])
  expect(shape(waiting)).toEqual(['Hand-off 3, open', 'Draft 11, queued'])
  // The question is still marked in the reply it was asked in.
  expect(items.find((item) => item.kind === 'email' && item.message.kind === 'reply')).toMatchObject({
    marks: ['do you pay referral fees?'],
  })
})

test('A Draft approved here leaves Waiting for you for the Thread, and the follow-up owed stays waiting', () => {
  const thread = approved()
  const shown = thread.drafts.find((written) => written.draft.id === answer.id)

  const { items, waiting } = timeline(thread, shown, runDates, new Map([[answer.id, { action: 'approved' }]]))

  expect(shape(items)).toEqual([longDate(FIRST_APPROVED), 'our first email', 'their reply', 'Draft 11, approved'])
  expect(shape(waiting)).toEqual(['Hand-off 3, follow-up owed'])
})

test('A Thread with nothing waiting has nothing in Waiting for you', () => {
  const thread = approved([{ ...fees, status: 'resolved', note: 'Rang them.' }])

  expect(timeline(thread, undefined, runDates).waiting).toEqual([])
})

test('Before approving, the Draft and the Hand-off each say that answering the Hand-off first gives one email', () => {
  const thread = b01()

  expect(leftOutLine(thread, answer)).toBe(
    "This reply doesn't answer their question on referral fees. Answer it above and it will be added to this email, or approve now and follow up separately.",
  )
  expect(handOffExplanation(thread, fees, { marked: true, failedAbove: false })).toBe(
    'Referral fees is a listed Hand-off topic, so it always comes to a person. The Draft below answers the other 2 questions. Answer this and the Draft is rewritten to answer all 3.',
  )
  expect(handOffAction(thread, fees).label).toBe('Rewrite the Draft with this')
})

test('A Draft that leaves out two questions names both, and neither Hand-off promises to answer all', () => {
  const isItFree: Schemas['HandOff'] = {
    ...fees,
    id: 4,
    cause: 'uncovered question',
    summary: 'Asks whether the review is free',
    question: asked('Asks whether the review is free', 'is it free?'),
  }
  const thread = b01({ handoffs: [fees, isItFree] })

  expect(leftOutLine(thread, answer)).toBe(
    "This reply doesn't answer 2 of their questions: referral fees and asks whether the review is free. Answer each above and it will be added to this email, or approve now and follow up separately.",
  )
  expect(handOffExplanation(thread, isItFree, { marked: false, failedAbove: false })).toBe(
    'Their question is not answered by the Fact sheet, so it came to a person. The Draft below answers the other 2 questions. Answer this and the Draft is rewritten to answer this as well.',
  )
})

test('A Draft that answers every question of its replies says nothing more', () => {
  const thread = b01({ handoffs: [] })

  expect(leftOutLine(thread, answer)).toBeNull()
})

test('Once the reply is approved, its Hand-off is a follow-up owed: the reply told them a team member will follow up', () => {
  const thread = approved()

  expect(handOffState(thread, fees)).toBe('follow-up owed')
  expect(handOffExplanation(thread, fees, { marked: true, failedAbove: false })).toBe(
    'Referral fees is a listed Hand-off topic, so it always comes to a person. Your reply on 21 Dec told them a team member will follow up on this.',
  )
  expect(handOffAction(thread, fees)).toEqual({
    label: 'Draft a reply from this',
    outlined: false,
    helper:
      'Answer it and the follow-up they were promised is drafted from the Fact sheet, this Thread and your answer. It is checked like any Draft and waits here for your approval. If they were answered another way, such as by phone, close this without an email.',
  })
})

test('A reply approved from Guidance on one Hand-off makes a follow-up owed on another Hand-off on the same reply', () => {
  const callBack: Schemas['HandOff'] = {
    ...fees,
    id: 5,
    summary: 'Asks for a call on Tuesday',
    question: asked('Asks for a call on Tuesday', 'Can someone call me Tuesday?', 'call-backs'),
    status: 'resolved',
  }
  const fromGuidance = { ...answer, answers: [], status: 'approved' as const, guidance: [{ handoff_id: 5, text: 'Sam will ring.' }] }
  const thread = b01({
    drafts: [firstEmail, fromGuidance],
    messages: [approvedEmail(firstEmail, FIRST_APPROVED), reply, approvedEmail(fromGuidance, ANSWER_APPROVED)],
    handoffs: [fees, callBack],
  })

  expect(handOffState(thread, fees)).toBe('follow-up owed')
})

test('A Hand-off on a reply no email answered is open, and nothing has been promised', () => {
  const thread = b01({ drafts: [firstEmail] })

  expect(handOffState(thread, fees)).toBe('open')
  expect(handOffExplanation(thread, fees, { marked: true, failedAbove: false })).toBe(
    'Referral fees is a listed Hand-off topic, so it always comes to a person. Nothing was drafted, so nothing has been promised.',
  )
})
