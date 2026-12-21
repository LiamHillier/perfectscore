import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { longDate } from '@/lib/format'
import { clientList, json, renderApp, stubApi } from '@/test/harness'
import { approvedEmail, outboxEntry, PASSED_CHECKS as checks, receivedReply } from '@/test/threads'

/**
 * B-01 on Day 2: its reply asked three questions, a reply Draft answers two from the Fact sheet,
 * and referral fees, a Hand-off topic, went to a person. Whatever needs the person waits below
 * the Thread; approving the Draft first leaves a follow-up owed on referral fees.
 */

const CLIENT = '/api/clients/perfect-score'

const runs: Schemas['RunLog'] = {
  runs: [
    { run_id: 1, run_date: '2026-12-21', status: 'completed', prospects_read: 14, replies_read: 0, outcomes: { draft: 6 }, usage: [] },
    { run_id: 2, run_date: '2026-12-22', status: 'completed', prospects_read: 2, replies_read: 5, outcomes: { draft: 1, 'hand off': 1 }, usage: [] },
  ],
  outside_runs: [],
}

const business: Schemas['Business'] = { domain: 'gcprestige.example', name: 'Gold Coast Prestige Cars', thread: 'B-01', state: 'contacted' }
const replyId = 'B-01 2026-12-21T13:20+10:00'

function asked(summary: string, quote: string, topic: string | null = null): Schemas['Question'] {
  return { reply: replyId, summary, quote, facts: [], topic }
}

const firstEmail: Schemas['Draft'] = {
  id: 1,
  thread: 'B-01',
  business: business.name,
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
  text: 'Hello,\n\nWe offer a free credit file review, booked within 5 business days.\n\nOn referral fees, a member of our team will follow up with you.\n\nReply "remove me" to stop.',
  facts_used: ['Free review', 'Booking time'],
  status: 'queued',
  answers: [
    asked('What Perfect Score does for declined customers', 'What do you actually do for my customers who get declined'),
    asked('How quickly they can be seen', 'how quickly can they be seen?'),
  ],
}

const fees: Schemas['HandOff'] = {
  id: 3,
  thread: 'B-01',
  business: business.name,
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
const sent: Schemas['Draft'] = { ...answer, status: 'approved' }
const firstMessage = approvedEmail(firstEmail, FIRST_APPROVED)
const answerMessage = approvedEmail(sent, ANSWER_APPROVED)

function row(approved: boolean): Schemas['ThreadSummary'] {
  return {
    business,
    waiting_draft: approved ? null : answer,
    message_count: approved ? 3 : 2,
    last_message: approved ? answerMessage : reply,
    handoffs: [fees],
    answered_replies: approved ? [replyId] : [],
  }
}

function thread(approved: boolean): Schemas['Thread'] {
  return {
    business,
    messages: approved ? [firstMessage, reply, answerMessage] : [firstMessage, reply],
    drafts: [
      { draft: firstEmail, run_date: '2026-12-21', reason: 'Eligible', body: firstEmail.text },
      { draft: approved ? sent : answer, run_date: '2026-12-22', reason: 'Covered by the Fact sheet', body: answer.text },
    ],
    prospects: [],
    handoffs: [fees],
    stop: null,
    unsubscribe_line: '',
  }
}

function api(approved: () => boolean) {
  return {
    'GET /api/clients': clientList('perfect-score'),
    [`GET ${CLIENT}`]: json(200, { name: 'Perfect Score', tagline: 'ACL 562270' }),
    [`GET ${CLIENT}/runs`]: json(200, runs),
    [`GET ${CLIENT}/simulation`]: json(200, { dates: [], next_date: null, running: null }),
    [`GET ${CLIENT}/threads`]: () => json(200, [row(approved())]),
    [`GET ${CLIENT}/outbox`]: () =>
      json(200, approved() ? [outboxEntry(firstEmail, FIRST_APPROVED), outboxEntry(sent, ANSWER_APPROVED)] : [outboxEntry(firstEmail, FIRST_APPROVED)]),
    [`GET ${CLIENT}/threads/B-01`]: () => json(200, thread(approved())),
  }
}

/** The date markers on the Thread, in order. */
function dateMarkers(region: HTMLElement): string[] {
  return within(region)
    .queryAllByText(/^\d{1,2} [A-Z][a-z]{2} \d{4}$/)
    .map((marker) => marker.textContent ?? '')
}

test('The open Hand-off and the Draft wait for you below the Thread, and each says to answer the Hand-off first for one email', async () => {
  stubApi(api(() => false))

  renderApp('/clients/perfect-score/threads?filter=needs&thread=B-01')

  const list = await screen.findByRole('list', { name: 'Threads' })
  expect(within(list).getByText('Reply drafted. One question needs your answer.')).toBeInTheDocument()
  const thread = await screen.findByRole('region', { name: 'Thread' })
  const waiting = await within(thread).findByRole('region', { name: 'Waiting for you' })

  // The open Hand-off first, then the Draft; the messages above, under one date marker.
  const [handOff, draft] = within(waiting).getAllByRole('article')
  expect(handOff).toHaveAccessibleName('Hand-off')
  expect(draft).toHaveAccessibleName('Draft')
  const theirReply = within(thread).getByText(/how quickly can they be seen/).closest('article')!
  expect(theirReply.compareDocumentPosition(waiting) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(dateMarkers(thread)).toEqual([longDate(FIRST_APPROVED)])

  expect(handOff).toHaveTextContent('Referral fees')
  expect(handOff).toHaveTextContent(
    'Referral fees is a listed Hand-off topic, so it always comes to a person. The Draft below answers the other 2 questions. Answer this and the Draft is rewritten to answer all 3.',
  )
  expect(within(handOff!).getByRole('button', { name: 'Rewrite the Draft with this' })).toBeInTheDocument()
  expect(draft).toHaveTextContent(
    "This reply doesn't answer their question on referral fees. Answer it above and it will be added to this email, or approve now and follow up separately.",
  )
})

test('Approving the Draft first leaves a follow-up owed: the Hand-off says what the reply told them, and the list agrees', async () => {
  let approved = false
  const requests = stubApi({
    ...api(() => approved),
    [`POST ${CLIENT}/drafts/11/approve`]: () => {
      approved = true
      return json(200, outboxEntry(sent, ANSWER_APPROVED))
    },
  })

  renderApp('/clients/perfect-score/threads?filter=needs&thread=B-01')

  const thread = await screen.findByRole('region', { name: 'Thread' })
  await within(thread).findByRole('region', { name: 'Waiting for you' })
  await userEvent.keyboard('a')
  await userEvent.keyboard('{Enter}')

  // The approved reply is part of the Thread now; only the Hand-off waits.
  const done = await within(thread).findByRole('status')
  expect(done).toHaveTextContent('Approved just now and written to the Outbox file. It was not sent.')
  const waiting = within(thread).getByRole('region', { name: 'Waiting for you' })
  expect(within(waiting).queryByRole('article', { name: 'Draft' })).not.toBeInTheDocument()
  expect(done.closest('article')!.compareDocumentPosition(waiting) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()

  const handOff = await within(waiting).findByRole('article', { name: 'Hand-off' })
  await waitFor(() => expect(handOff).toHaveTextContent('Follow-up owed'))
  expect(handOff).toHaveTextContent(
    'Referral fees is a listed Hand-off topic, so it always comes to a person. Your reply on 21 Dec told them a team member will follow up on this.',
  )
  expect(handOff).toHaveTextContent(
    'Answer it and the follow-up they were promised is drafted from the Fact sheet, this Thread and your answer. It is checked like any Draft and waits here for your approval. If they were answered another way, such as by phone, close this without an email.',
  )
  expect(within(handOff).getByRole('button', { name: 'Draft a reply from this' })).toBeInTheDocument()
  expect(within(handOff).getByRole('button', { name: 'Close without an email' })).toBeInTheDocument()

  // B-01 stays in Needs you, named a follow-up owed there as in its Thread.
  const list = screen.getByRole('list', { name: 'Threads' })
  await waitFor(() => expect(within(list).getByText('Follow-up owed')).toBeInTheDocument())
  expect(within(list).queryByText('Referral fees')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Needs you, 1', pressed: true })).toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'POST')).toHaveLength(1)
})

test('Coming back to a Thread with a follow-up owed shows the reply that promised it, then the Hand-off waiting', async () => {
  stubApi(api(() => true))

  renderApp('/clients/perfect-score/threads?filter=handoffs&thread=B-01')

  const thread = await screen.findByRole('region', { name: 'Thread' })
  const waiting = await within(thread).findByRole('region', { name: 'Waiting for you' })
  expect(within(waiting).getAllByRole('article')).toHaveLength(1)
  expect(within(waiting).getByRole('article', { name: 'Hand-off' })).toHaveTextContent('Follow-up owed')
  // The reply that promised the follow-up is the last email, shown in full above.
  const promised = within(thread).getByText('On referral fees, a member of our team will follow up with you.')
  expect(promised.compareDocumentPosition(waiting) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(dateMarkers(thread)).toEqual([longDate(FIRST_APPROVED)])
  const list = screen.getByRole('list', { name: 'Threads' })
  expect(within(list).getByText('Follow-up owed')).toBeInTheDocument()
  expect(within(list).getByText('Whether Perfect Score pays referral fees')).toBeInTheDocument()
})
