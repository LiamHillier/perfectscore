import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { clientList, json, renderApp, stubApi } from '@/test/harness'

const CLIENT = '/api/clients/perfect-score'

const runs: Schemas['RunLog'] = {
  runs: [
    { run_id: 1, run_date: '2026-12-21', status: 'completed', prospects_read: 14, replies_read: 0, outcomes: { draft: 6, skip: 8 }, usage: [] },
    { run_id: 2, run_date: '2026-12-22', status: 'completed', prospects_read: 2, replies_read: 5, outcomes: { 'hand off': 2 }, usage: [] },
  ],
  outside_runs: [],
}

const checks: Schemas['CheckResult'][] = [
  { name: "Client's name", passed: true, reason: 'Names Perfect Score' },
  { name: 'Unsubscribe line', passed: true, reason: 'Has the unsubscribe line' },
  { name: 'Promise wording', passed: true, reason: 'Uses no promise wording' },
  { name: 'Customer details', passed: true, reason: 'Asks for no customer details' },
  { name: 'Reviewer', passed: true, reason: 'Every claim is in the Facts used' },
]

const b14Business: Schemas['Business'] = {
  domain: 'gcbizacc.example',
  name: 'GC Business Accountants',
  thread: 'B-14',
  state: 'contacted',
}

const firstEmail: Schemas['Draft'] = {
  id: 5,
  thread: 'B-14',
  business: b14Business.name,
  recipient: 'office@gcbizacc.example',
  subject: 'Introducing Perfect Score',
  text: 'Hello,\n\nI am writing from Perfect Score.\n\nReply "remove me" to stop.',
  facts_used: ['Who we are'],
  status: 'approved',
  checks,
  answers: [],
  guidance: [],
  usage: [],
}

const quote = 'Could someone give me a call on Tuesday?'
const reply: Schemas['Message'] = {
  kind: 'reply',
  at: '2026-12-22T11:00:00+10:00',
  subject: null,
  text: `Thanks for the email. ${quote} Mornings are best.\n\nSam`,
  draft_id: null,
}

const callBack: Schemas['HandOff'] = {
  id: 3,
  thread: 'B-14',
  business: b14Business.name,
  cause: 'hand-off topic',
  summary: 'Asks for a phone call on Tuesday',
  status: 'open',
  run_id: 2,
  item_kind: 'reply',
  item_id: 'B-14 2026-12-22T11:00+10:00',
  question: { reply: 'B-14 2026-12-22T11:00+10:00', summary: 'Asks for a phone call on Tuesday', quote, facts: [], topic: 'call-backs' },
}

const b14Row: Schemas['ThreadSummary'] = {
  business: b14Business,
  waiting_draft: null,
  message_count: 2,
  last_message: reply,
  handoffs: [callBack],
}

const b14: Schemas['Thread'] = {
  business: b14Business,
  messages: [
    { kind: 'email', at: '2026-12-21T09:41:00+10:00', subject: firstEmail.subject, text: firstEmail.text, draft_id: 5 },
    reply,
  ],
  drafts: [{ draft: firstEmail, run_date: '2026-12-21', reason: 'Eligible', body: firstEmail.text }],
  prospects: [],
  handoffs: [callBack],
  stop: null,
  unsubscribe_line: '',
}

/** The writes the dashboard made, in order, with their bodies. */
async function posts(requests: Request[]): Promise<[string, unknown][]> {
  return Promise.all(
    requests
      .filter((request) => request.method === 'POST')
      .map(async (request) => [`POST ${new URL(request.url).pathname}`, await request.clone().json()] as [string, unknown]),
  )
}

const api = {
  'GET /api/clients': clientList('perfect-score'),
  [`GET ${CLIENT}`]: json(200, { name: 'Perfect Score', tagline: 'ACL 562270' }),
  [`GET ${CLIENT}/runs`]: json(200, runs),
  [`GET ${CLIENT}/simulation`]: json(200, { dates: [], next_date: null, running: null }),
  [`GET ${CLIENT}/outbox`]: json(200, []),
}

test('An open Hand-off is answered in its Thread, and closing it without an email asks first', async () => {
  let closed = false
  const note = 'Rang them on Monday; booked a call for Tuesday.'
  const resolved: Schemas['HandOff'] = { ...callBack, status: 'resolved', note }
  const requests = stubApi({
    ...api,
    [`GET ${CLIENT}/threads`]: () => json(200, closed ? [{ ...b14Row, handoffs: [] }] : [b14Row]),
    [`GET ${CLIENT}/threads/B-14`]: () => json(200, closed ? { ...b14, handoffs: [resolved] } : b14),
    [`POST ${CLIENT}/handoffs/3/resolve`]: () => {
      closed = true
      return json(200, resolved)
    },
  })

  renderApp('/clients/perfect-score/threads?filter=handoffs')

  expect(await screen.findByRole('button', { name: 'Hand-offs, 1', pressed: true })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Needs you, 1' })).toBeInTheDocument()
  expect(screen.getByText('1 Hand-off to answer')).toBeInTheDocument()
  const list = screen.getByRole('list', { name: 'Threads' })
  expect(within(list).getByText('Call-backs')).toBeInTheDocument()
  expect(within(list).getByText('Asks for a phone call on Tuesday')).toBeInTheDocument()

  const thread = await screen.findByRole('region', { name: 'Thread' })
  const handOff = await within(thread).findByRole('article', { name: 'Hand-off' })
  expect(handOff).toHaveTextContent('Hand-off · for you')
  expect(within(handOff).getByRole('heading', { name: 'Asks for a phone call on Tuesday' })).toBeInTheDocument()
  expect(handOff).toHaveTextContent('Call-backs is a listed Hand-off topic')
  // The question is marked in the reply, in the words it was asked in.
  const marked = thread.querySelector('mark')
  expect(marked).toHaveTextContent(quote)
  expect(screen.getByText('Opened by')).toBeInTheDocument()
  expect(await screen.findByText('The run of 22 Dec 2026')).toBeInTheDocument()

  const draft = within(handOff).getByRole('button', { name: 'Draft a reply from this' })
  const close = within(handOff).getByRole('button', { name: 'Close without an email' })
  expect(handOff).toHaveTextContent(
    'Answer it and a reply is drafted from the Fact sheet, this Thread and your answer. It is checked like any Draft and waits here for your approval. Or close this without an email.',
  )
  expect(draft).toBeDisabled()
  expect(close).toBeDisabled()

  await userEvent.type(within(handOff).getByRole('textbox', { name: 'Your answer, or a note' }), note)
  expect(draft).toBeEnabled()
  await userEvent.click(close)

  const asking = screen.getByRole('alertdialog', { name: 'Close this Hand-off without an email?' })
  expect(asking).toHaveTextContent('No email is drafted for GC Business Accountants')
  await userEvent.keyboard('{Escape}')
  expect(await posts(requests)).toEqual([])

  await userEvent.click(close)
  await userEvent.keyboard('{Enter}')

  const strip = await within(thread).findByText('Hand-off closed without an email: asks for a phone call on Tuesday')
  expect(strip.closest('article')).toHaveTextContent('Resolved')
  expect(strip.closest('article')).toHaveTextContent(note)
  expect(within(thread).queryByRole('textbox')).not.toBeInTheDocument()
  expect(await posts(requests)).toEqual([[`POST ${CLIENT}/handoffs/3/resolve`, { note }]])
})

test('Drafting from Guidance shows a model error beside the actions, then the answered Hand-off', async () => {
  const guidance = 'Yes. We will call next Tuesday between 10 and 12.'
  const fromGuidance: Schemas['Draft'] = {
    ...firstEmail,
    id: 9,
    subject: 'Re: Introducing Perfect Score',
    text: 'Hello Sam,\n\nSomeone from our team will call you on Tuesday.\n\nReply "remove me" to stop.',
    facts_used: [],
    status: 'queued',
    guidance: [{ handoff_id: 3, text: guidance }],
    written_at: '2026-12-22T14:10:00+10:00',
  }
  let drafted = false
  const answered: Schemas['HandOff'] = { ...callBack, guidance, guidance_draft: fromGuidance }
  const requests = stubApi({
    ...api,
    [`GET ${CLIENT}/threads`]: () =>
      json(200, [drafted ? { ...b14Row, waiting_draft: fromGuidance, handoffs: [answered] } : b14Row]),
    [`GET ${CLIENT}/threads/B-14`]: () =>
      json(
        200,
        drafted
          ? { ...b14, handoffs: [answered], drafts: [...b14.drafts, { draft: fromGuidance, run_date: null, reason: null, body: fromGuidance.text }] }
          : b14,
      ),
    [`POST ${CLIENT}/handoffs/3/draft`]: () => {
      if (requests.filter((request) => request.url.endsWith('/draft')).length === 1) {
        return json(502, { detail: 'The Writer gave no usable answer: overloaded' })
      }
      drafted = true
      return json(200, { draft: fromGuidance, replaced: null })
    },
  })

  renderApp('/clients/perfect-score/threads?filter=needs&thread=B-14')

  const thread = await screen.findByRole('region', { name: 'Thread' })
  const handOff = await within(thread).findByRole('article', { name: 'Hand-off' })
  await userEvent.type(within(handOff).getByRole('textbox', { name: 'Your answer, or a note' }), guidance)
  await userEvent.click(within(handOff).getByRole('button', { name: 'Draft a reply from this' }))

  const refused = await within(handOff).findByRole('alert')
  expect(refused).toHaveTextContent('Nothing was drafted · the Hand-off stays open')
  expect(refused).toHaveTextContent('The Writer gave no usable answer: overloaded')
  expect(within(handOff).getByRole('textbox')).toHaveValue(guidance)

  await userEvent.click(within(handOff).getByRole('button', { name: 'Draft a reply from this' }))

  const answeredCard = await within(thread).findByRole('article', { name: 'Hand-off answered by you' })
  expect(answeredCard).toHaveTextContent('Your Guidance, 22 Dec')
  expect(answeredCard).toHaveTextContent(guidance)
  expect(answeredCard).toHaveTextContent(
    'The Draft below was written from this. Approving it resolves this Hand-off. Rejecting it leaves the Hand-off open for another answer.',
  )
  expect(within(thread).queryByRole('textbox')).not.toBeInTheDocument()
  expect(within(thread).getByRole('article', { name: 'Draft' })).toHaveTextContent('Someone from our team will call you on Tuesday.')
  expect(screen.getByText('Your Guidance. No Facts were needed.')).toBeInTheDocument()
  expect(screen.getByText('You answered the Hand-off, so a reply was drafted')).toBeInTheDocument()
  await waitFor(() => expect(screen.getByRole('list', { name: 'Threads' })).toHaveTextContent('Reply drafted from your answer'))
  expect(await posts(requests)).toEqual([
    [`POST ${CLIENT}/handoffs/3/draft`, { guidance }],
    [`POST ${CLIENT}/handoffs/3/draft`, { guidance }],
  ])
})

test('A Draft that failed a check is shown in full above its Hand-off and cannot be approved', async () => {
  const failed: Schemas['Draft'] = {
    ...firstEmail,
    id: 8,
    thread: 'B-03',
    business: 'Coastal Home Loans',
    subject: 'Re: Introducing Perfect Score',
    text: 'Hello,\n\nMost files we review are approved within a week.\n\nReply "remove me" to stop.',
    status: 'failed',
    checks: [
      ...checks.slice(0, 4),
      { name: 'Reviewer', passed: false, reason: '"Most files we review are approved within a week" is not in the Fact sheet.' },
    ],
  }
  const handOff: Schemas['HandOff'] = {
    id: 4,
    thread: 'B-03',
    business: 'Coastal Home Loans',
    cause: 'reviewer',
    summary: 'Draft reply makes a claim the Fact sheet does not support',
    status: 'open',
    run_id: 2,
    item_kind: 'reply',
    item_id: 'B-03 2026-12-22T08:10+10:00',
    draft: failed,
  }
  const business: Schemas['Business'] = { domain: 'coastalhl.example', name: 'Coastal Home Loans', thread: 'B-03', state: 'contacted' }
  const replyMessage: Schemas['Message'] = { kind: 'reply', at: '2026-12-22T08:10:00+10:00', subject: null, text: 'Do you guarantee approval?', draft_id: null }
  stubApi({
    ...api,
    [`GET ${CLIENT}/threads`]: json(200, [{ business, waiting_draft: null, message_count: 2, last_message: replyMessage, handoffs: [handOff] }]),
    [`GET ${CLIENT}/threads/B-03`]: json(200, {
      business,
      messages: [{ kind: 'email', at: '2026-12-21T09:41:00+10:00', subject: 'Introducing Perfect Score', text: 'Hello', draft_id: 2 }, replyMessage],
      drafts: [{ draft: failed, run_date: '2026-12-22', reason: 'Failed the Reviewer', body: failed.text }],
      prospects: [],
      handoffs: [handOff],
      stop: null,
      unsubscribe_line: '',
    } satisfies Schemas['Thread']),
  })

  renderApp('/clients/perfect-score/threads?filter=handoffs&thread=B-03')

  const list = await screen.findByRole('list', { name: 'Threads' })
  expect(within(list).getByText('Failed check')).toBeInTheDocument()
  const thread = await screen.findByRole('region', { name: 'Thread' })
  const stopped = await within(thread).findByRole('article', { name: 'Failed Draft' })
  expect(stopped).toHaveTextContent('Cannot be approved')
  expect(stopped).toHaveTextContent('Failed the Reviewer · kept out of the Approval queue')
  expect(stopped).toHaveTextContent('"Most files we review are approved within a week" is not in the Fact sheet.')
  expect(stopped).toHaveTextContent('Most files we review are approved within a week.')
  expect(within(stopped).queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
  // The failed Draft comes first, then its Hand-off.
  const card = within(thread).getByRole('article', { name: 'Hand-off' })
  expect(stopped.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(within(card).getByRole('button', { name: 'Draft again from this' })).toBeDisabled()
  expect(card).toHaveTextContent('Say what to change and a new Draft is written')
})

test("A Suppressed Business's Thread shows its Stop after the reply that caused it, and no action", async () => {
  const business: Schemas['Business'] = { domain: 'northsidefinance.example', name: 'Northside Finance Brokers', thread: 'B-02', state: 'suppressed' }
  const stopReply: Schemas['Message'] = { kind: 'reply', at: '2026-12-21T15:45:00+10:00', subject: null, text: 'Please remove me from your list.', draft_id: null }
  stubApi({
    ...api,
    [`GET ${CLIENT}/threads`]: json(200, [{ business, waiting_draft: null, message_count: 2, last_message: stopReply, handoffs: [] }]),
    [`GET ${CLIENT}/threads/B-02`]: json(200, {
      business,
      messages: [{ kind: 'email', at: '2026-12-21T09:41:00+10:00', subject: 'Introducing Perfect Score', text: 'Hello', draft_id: 2 }, stopReply],
      drafts: [],
      prospects: [],
      handoffs: [],
      stop: {
        domain: business.domain,
        business: business.name,
        thread: 'B-02',
        suppressed_on: '2026-12-22',
        reply: 'B-02 2026-12-21T15:45+10:00',
        rule: 'Stop keyword',
        reason: 'Matched the Stop keyword "remove me"; Business Suppressed for good, no Draft',
      },
      unsubscribe_line: '',
    } satisfies Schemas['Thread']),
  })

  renderApp('/clients/perfect-score/threads?filter=all&thread=B-02')

  const list = await screen.findByRole('list', { name: 'Threads' })
  expect(within(list).getByText('Asked to be removed. No reply drafted.')).toBeInTheDocument()
  const thread = await screen.findByRole('region', { name: 'Thread' })
  const stop = await within(thread).findByRole('status', { name: 'Stop' })
  expect(stop).toHaveTextContent('Stop · no reply drafted')
  expect(stop).toHaveTextContent('Suppressed')
  expect(stop).toHaveTextContent('A Stop is permanent.')
  const replyCard = within(thread).getByText('Please remove me from your list.').closest('article')!
  expect(replyCard.compareDocumentPosition(stop) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(screen.getByText('This Stop')).toBeInTheDocument()
  expect(screen.getByText('Suppressed 22 Dec')).toBeInTheDocument()
  expect(screen.getByText('Matched the Stop keyword "remove me"; Business Suppressed for good, no Draft')).toBeInTheDocument()
  expect(within(thread).queryByRole('button', { name: /Approve|Draft|Close/ })).not.toBeInTheDocument()
})

test('A Hand-off for a Prospect the Decider was unsure about drafts a first email', async () => {
  const business: Schemas['Business'] = { domain: 'nerangmotors.example', name: 'Nerang Motors', thread: 'B-15', state: 'new' }
  const unsure: Schemas['HandOff'] = {
    id: 6,
    thread: 'B-15',
    business: 'Nerang Motors',
    cause: 'decider unsure',
    summary: 'Unclear whether it sells cars on finance',
    status: 'open',
    run_id: 2,
    item_kind: 'prospect',
    item_id: 'B-15',
  }
  stubApi({
    ...api,
    [`GET ${CLIENT}/threads`]: json(200, [{ business, waiting_draft: null, message_count: 0, last_message: null, handoffs: [unsure] }]),
    [`GET ${CLIENT}/threads/B-15`]: json(200, {
      business,
      messages: [],
      drafts: [],
      prospects: [
        {
          fields: [{ name: 'id', value: 'B-15' }, { name: 'business', value: 'Nerang Motors' }, { name: 'type', value: 'car dealer' }, { name: 'suburb', value: 'Nerang' }, { name: 'postcode', value: '4211' }, { name: 'email', value: 'hello@nerangmotors.example' }],
          run_date: '2026-12-22',
          decision: { item_kind: 'prospect', item_id: 'B-15', subject: 'Nerang Motors', outcome: 'hand off', rule: 'Decider', reason: 'Unclear whether it sells cars on finance', failures: [] },
        },
      ],
      handoffs: [unsure],
      stop: null,
      unsubscribe_line: '',
    } satisfies Schemas['Thread']),
  })

  renderApp('/clients/perfect-score/threads?filter=handoffs&thread=B-15')

  const list = await screen.findByRole('list', { name: 'Threads' })
  expect(within(list).getByText('Decider unsure')).toBeInTheDocument()
  const thread = await screen.findByRole('region', { name: 'Thread' })
  const card = await within(thread).findByRole('article', { name: 'Hand-off' })
  expect(within(card).getByRole('button', { name: 'Draft the first email from this' })).toBeDisabled()
  expect(screen.getByText('New, not yet drafted for')).toBeInTheDocument()
  expect(within(thread).queryByText('No reply yet.')).not.toBeInTheDocument()
})
