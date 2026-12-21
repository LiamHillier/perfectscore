import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { time } from '@/lib/format'
import { clientList, expectEveryScrollingPartToHoldItsContent, json, renderApp, stubApi } from '@/test/harness'

const CLIENT = '/api/clients/perfect-score'

const noRuns: Schemas['RunLog'] = { runs: [], outside_runs: [] }

const unsubscribeLine = 'Reply "remove me" to stop.'
const b01Body = 'Hello,\n\nI am writing from Perfect Score.\n\nThe Perfect Score team'

const b01Draft: Schemas['Draft'] = {
  id: 1,
  thread: 'B-01',
  business: 'Gold Coast Prestige Cars',
  recipient: 'sales@gcprestige.example',
  subject: 'Introducing Perfect Score',
  text: `${b01Body}\n\n${unsubscribeLine}`,
  facts_used: ['Who we are', 'Free review'],
  status: 'queued',
  checks: [
    { name: "Client's name", passed: true, reason: 'Names Perfect Score' },
    { name: 'Unsubscribe line', passed: true, reason: 'Has the unsubscribe line' },
    { name: 'Promise wording', passed: true, reason: 'Uses no promise wording' },
    { name: 'Customer details', passed: true, reason: 'Asks for no customer details' },
    { name: 'Reviewer', passed: true, reason: 'Every claim is in the Facts used' },
  ],
  answers: [],
  guidance: [],
  usage: [],
}

const b04Email: Schemas['OutboxEntry'] = {
  draft_id: 4,
  thread: 'B-04',
  business: 'Surf City Property Management',
  recipient: 'rentals@surfcitypm.example',
  subject: 'Introducing Perfect Score',
  text: 'Hello,\n\nI am writing from Perfect Score.',
  approved_at: '2026-12-21T16:30:00+10:00',
}

const threads: Schemas['ThreadSummary'][] = [
  {
    business: { domain: 'gcprestige.example', name: 'Gold Coast Prestige Cars', thread: 'B-01', state: 'claimed' },
    waiting_draft: b01Draft,
    message_count: 0,
    last_message: null,
    handoffs: [],
  },
  {
    business: { domain: 'surfcitypm.example', name: 'Surf City Property Management', thread: 'B-04', state: 'contacted' },
    waiting_draft: null,
    message_count: 1,
    last_message: { kind: 'email', at: b04Email.approved_at, subject: b04Email.subject, text: b04Email.text, draft_id: 4 },
    handoffs: [],
  },
]

const b01: Schemas['Thread'] = {
  business: threads[0]!.business,
  messages: [],
  drafts: [{ draft: b01Draft, run_date: '2026-12-21', reason: 'Eligible', body: b01Body }],
  prospects: [
    {
      fields: [{ name: 'id', value: 'B-01' }, { name: 'business', value: 'Gold Coast Prestige Cars' }, { name: 'type', value: 'car dealer' }, { name: 'suburb', value: 'Southport' }, { name: 'postcode', value: '4215' }, { name: 'email', value: 'sales@gcprestige.example' }],
      run_date: '2026-12-21',
      decision: { item_kind: 'prospect', item_id: 'B-01', subject: 'Gold Coast Prestige Cars', outcome: 'draft', rule: 'Passed all rules', reason: 'Eligible', failures: [] },
    },
  ],
  handoffs: [],
  unsubscribe_line: unsubscribeLine,
}

test('Threads lists what needs a person and approves the Draft shown', async () => {
  // After approval the API answers as the real one does: B-01 has left the Approval queue.
  let approved = false
  const b01Approved: Schemas['Business'] = { ...threads[0]!.business, state: 'contacted' }
  const b01Email = { ...b04Email, draft_id: 1, thread: 'B-01', business: b01Draft.business, recipient: b01Draft.recipient }
  const requests = stubApi({
    'GET /api/clients': clientList({ client: 'perfect-score', name: 'Perfect Score', tagline: 'ACL 562270' }),
    [`GET ${CLIENT}`]: json(200, { name: 'Perfect Score', tagline: 'ACL 562270' }),
    [`GET ${CLIENT}/runs`]: json(200, noRuns),
    [`GET ${CLIENT}/simulation`]: json(200, { dates: [], next_date: null, running: null }),
    [`GET ${CLIENT}/threads`]: () =>
      json(200, approved ? [{ ...threads[0]!, business: b01Approved, waiting_draft: null }, threads[1]] : threads),
    [`GET ${CLIENT}/outbox`]: () => json(200, approved ? [b04Email, b01Email] : [b04Email]),
    [`GET ${CLIENT}/threads/B-01`]: () =>
      json(
        200,
        approved
          ? {
              ...b01,
              business: b01Approved,
              messages: [{ kind: 'email', at: b01Email.approved_at, subject: b01Draft.subject, text: b01Draft.text, draft_id: 1 }],
              drafts: [{ ...b01.drafts[0]!, draft: { ...b01Draft, status: 'approved' } }],
            }
          : b01,
      ),
    [`POST ${CLIENT}/drafts/1/approve`]: () => {
      approved = true
      return json(200, b01Email)
    },
  })

  const { router } = renderApp('/')

  expect(await screen.findByRole('heading', { level: 1, name: 'Threads' })).toBeInTheDocument()
  // The address names the Thread on screen, so it stays there when its row leaves the list.
  await waitFor(() => expect(router.state.location.search).toEqual({ filter: 'needs', thread: 'B-01' }))
  const nav = screen.getByRole('navigation', { name: 'Main' })
  expect(await within(nav).findByText('Perfect Score')).toBeInTheDocument()
  expect(within(nav).getByText('ACL 562270')).toBeInTheDocument()
  expect(within(nav).getByRole('link', { name: 'Threads, 1 needs you' })).toBeInTheDocument()
  expect(screen.getByText('Nothing is sent from here')).toBeInTheDocument()
  expect(screen.getByText('1 needs you: 1 Draft to approve')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Needs you, 1', pressed: true })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Outbox, 1' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'All, 2' })).toBeInTheDocument()

  const list = screen.getByRole('list', { name: 'Threads' })
  expect(within(list).getByText('Draft waiting')).toBeInTheDocument()
  expect(within(list).queryByText('Surf City Property Management')).not.toBeInTheDocument()

  const thread = screen.getByRole('region', { name: 'Thread' })
  expect(await within(thread).findByRole('heading', { name: 'Gold Coast Prestige Cars' })).toBeInTheDocument()
  expect(within(thread).getByText('Draft waiting for approval')).toBeInTheDocument()
  expect(screen.getByText('Eligible')).toBeInTheDocument()
  expect(screen.getByText('Passed 4 code checks and the Reviewer')).toBeInTheDocument()
  expect(screen.getByRole('list', { name: 'Facts used' })).toHaveTextContent('Who we areFree review')

  await userEvent.keyboard('a')

  const asking = screen.getByRole('alertdialog', {
    name: 'Approve the first email to Gold Coast Prestige Cars?',
  })
  expect(asking).toHaveTextContent(
    'It is written to the Outbox file and Gold Coast Prestige Cars becomes Contacted. Nothing is sent.',
  )
  expect(posts(requests)).toEqual([])

  await userEvent.keyboard('{Enter}')

  expect(await within(thread).findByRole('status')).toHaveTextContent(
    'Approved just now and written to the Outbox file. It was not sent.',
  )
  expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
  expect(posts(requests)).toEqual([`POST ${CLIENT}/drafts/1/approve`])
  expectEveryScrollingPartToHoldItsContent()
})

/** The writes the dashboard made, in order. */
function posts(requests: Request[]): string[] {
  return requests
    .filter((request) => request.method === 'POST')
    .map((request) => `POST ${new URL(request.url).pathname}`)
}

const threadsApi = {
  'GET /api/clients': clientList('perfect-score'),
  [`GET ${CLIENT}`]: json(200, { name: 'Perfect Score', tagline: 'ACL 562270' }),
  [`GET ${CLIENT}/runs`]: json(200, noRuns),
  [`GET ${CLIENT}/simulation`]: json(200, { dates: [], next_date: null, running: null }),
  [`GET ${CLIENT}/threads`]: json(200, threads),
  [`GET ${CLIENT}/outbox`]: json(200, [b04Email]),
  [`GET ${CLIENT}/threads/B-01`]: json(200, b01),
}

test('Approve all asks first: Esc leaves every Draft waiting, Enter approves them', async () => {
  const requests = stubApi({
    ...threadsApi,
    [`POST ${CLIENT}/drafts/approve-all`]: json(200, {
      approved: [{ ...b04Email, draft_id: 1, thread: 'B-01' }],
      refused: {},
    }),
  })

  renderApp('/')
  await screen.findByRole('heading', { level: 2, name: 'Gold Coast Prestige Cars' })
  const approveAll = screen.getByRole('button', { name: 'Approve all waiting Drafts (1)' })

  await userEvent.click(approveAll)
  const asking = screen.getByRole('alertdialog', { name: 'Approve the one waiting Draft?' })
  expect(asking).toHaveTextContent(
    'It is written to the Outbox file and its Business becomes Contacted. Nothing is sent.',
  )
  await userEvent.keyboard('{Escape}')

  expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
  expect(posts(requests)).toEqual([])

  await userEvent.click(approveAll)
  await userEvent.keyboard('{Enter}')

  const thread = screen.getByRole('region', { name: 'Thread' })
  expect(await within(thread).findByRole('status')).toHaveTextContent('Approved just now')
  expect(posts(requests)).toEqual([`POST ${CLIENT}/drafts/approve-all`])
})

test('Reject asks first and goes through only once confirmed', async () => {
  const requests = stubApi({
    ...threadsApi,
    [`POST ${CLIENT}/drafts/1/reject`]: new Response(null, { status: 204 }),
  })

  renderApp('/')
  const thread = await screen.findByRole('region', { name: 'Thread' })
  await within(thread).findByRole('heading', { name: 'Gold Coast Prestige Cars' })

  await userEvent.keyboard('r')
  const asking = screen.getByRole('alertdialog', {
    name: 'Reject the first email to Gold Coast Prestige Cars?',
  })
  expect(asking).toHaveTextContent('Nothing is written to the Outbox, and this Draft can never be approved.')
  await userEvent.click(within(asking).getByRole('button', { name: 'Cancel' }))

  expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
  expect(posts(requests)).toEqual([])

  await userEvent.click(within(thread).getByRole('button', { name: /Reject/ }))
  await userEvent.click(
    within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Reject' }),
  )

  expect(await within(thread).findByRole('status')).toHaveTextContent(
    'Rejected. Nothing was written to the Outbox.',
  )
  expect(posts(requests)).toEqual([`POST ${CLIENT}/drafts/1/reject`])
})

test('A refusal after confirming still shows its reason beside the buttons', async () => {
  stubApi({
    ...threadsApi,
    [`POST ${CLIENT}/drafts/1/approve`]: json(409, {
      detail: 'Gold Coast Prestige Cars is Suppressed; nothing can be written to it',
    }),
  })

  renderApp('/')
  const thread = await screen.findByRole('region', { name: 'Thread' })
  await within(thread).findByRole('heading', { name: 'Gold Coast Prestige Cars' })

  await userEvent.click(within(thread).getByRole('button', { name: /Approve/ }))
  await userEvent.keyboard('{Enter}')

  const refused = await within(thread).findByRole('alert')
  expect(refused).toHaveTextContent('Not approved · nothing was written to the Outbox')
  expect(refused).toHaveTextContent('Gold Coast Prestige Cars is Suppressed; nothing can be written to it')
  expect(within(thread).getByRole('button', { name: /Approve/ })).toBeInTheDocument()
})

test('Edit opens the body in a text box, shows a refused edit, and saves one that passes', async () => {
  const unsubscribe = 'Reply "remove me" to stop.'
  const writerBody = 'Hello,\n\nI am writing from Perfect Score.\n\nThe Perfect Score team'
  const promising = 'Hello,\n\nWe guarantee Perfect Score can help.\n\nThe Perfect Score team'
  const ownWords = 'Hi there,\n\nI write from Perfect Score.\n\nThe Perfect Score team'
  const edited: Schemas['Draft'] = {
    ...b01Draft,
    text: `${ownWords}\n\n${unsubscribe}`,
    writer_text: b01Draft.text,
    edited_at: '2026-12-21T16:10:00+10:00',
  }
  let saved = false
  const requests = stubApi({
    'GET /api/clients': clientList('perfect-score'),
    [`GET ${CLIENT}`]: json(200, { name: 'Perfect Score', tagline: 'ACL 562270' }),
    [`GET ${CLIENT}/runs`]: json(200, noRuns),
    [`GET ${CLIENT}/simulation`]: json(200, { dates: [], next_date: null, running: null }),
    [`GET ${CLIENT}/threads`]: json(200, threads),
    [`GET ${CLIENT}/outbox`]: json(200, [b04Email]),
    [`GET ${CLIENT}/threads/B-01`]: () =>
      json(200, saved ? { ...b01, drafts: [{ ...b01.drafts[0]!, draft: edited }] } : b01),
    [`POST ${CLIENT}/drafts/1/edit`]: () => {
      if (requests.filter((request) => request.url.endsWith('/edit')).length === 1) {
        return json(409, { detail: 'Failed the Promise wording check: Uses promise wording: "we guarantee"' })
      }
      saved = true
      return json(200, edited)
    },
  })

  renderApp('/')
  const thread = await screen.findByRole('region', { name: 'Thread' })
  expect(await within(thread).findByRole('heading', { name: 'Gold Coast Prestige Cars' })).toBeInTheDocument()

  await userEvent.click(within(thread).getByRole('button', { name: 'Edit' }))

  const box = within(thread).getByRole('textbox', { name: 'Body' })
  expect(box).toHaveValue(writerBody)
  expect(within(thread).getByText('Introducing Perfect Score')).toBeInTheDocument()
  expect(within(thread).getByText(unsubscribe)).toBeInTheDocument()
  expect(within(thread).queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()

  await userEvent.clear(box)
  await userEvent.type(box, promising)
  await userEvent.click(within(thread).getByRole('button', { name: 'Save' }))

  const refused = await within(thread).findByRole('alert')
  expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument() // saving an edit does not ask
  expect(refused).toHaveTextContent('Not saved · the Draft is unchanged')
  expect(refused).toHaveTextContent('Failed the Promise wording check: Uses promise wording: "we guarantee"')
  expect(box).toHaveValue(promising)

  await userEvent.clear(box)
  await userEvent.type(box, ownWords)
  await userEvent.click(within(thread).getByRole('button', { name: 'Save' }))

  expect(await screen.findByText(/edited by a person/)).toBeInTheDocument()
  expect(within(thread).queryByRole('textbox')).not.toBeInTheDocument()
  expect(within(thread).getByText('I write from Perfect Score.')).toBeInTheDocument()
  expect(screen.getByText("Passed 4 code checks on the edit; the Reviewer passed the Writer's version")).toBeInTheDocument()
  await userEvent.click(within(thread).getByRole('button', { name: "Show the Writer's version" }))
  expect(within(thread).getByText('I am writing from Perfect Score.')).toBeInTheDocument()
  const body = await requests.findLast((request) => request.url.endsWith('/edit'))!.clone().json()
  expect(body).toEqual({ body: ownWords })
})

test('Picking another Thread shows it from its top and leaves the list where it was', async () => {
  stubApi({
    'GET /api/clients': clientList('perfect-score'),
    [`GET ${CLIENT}`]: json(200, { name: 'Perfect Score', tagline: 'ACL 562270' }),
    [`GET ${CLIENT}/runs`]: json(200, noRuns),
    [`GET ${CLIENT}/simulation`]: json(200, { dates: [], next_date: null, running: null }),
    [`GET ${CLIENT}/threads`]: json(200, threads),
    [`GET ${CLIENT}/outbox`]: json(200, [b04Email]),
    [`GET ${CLIENT}/threads/B-01`]: json(200, b01),
    [`GET ${CLIENT}/threads/B-04`]: json(200, {
      business: threads[1]!.business,
      messages: [{ kind: 'email', at: b04Email.approved_at, subject: b04Email.subject, text: b04Email.text, draft_id: 4 }],
      drafts: [],
      prospects: [],
      handoffs: [],
      unsubscribe_line: unsubscribeLine,
    } satisfies Schemas['Thread']),
  })

  renderApp('/clients/perfect-score/threads?filter=all')

  const list = await screen.findByRole('list', { name: 'Threads' })
  const listArea = scrollAreaOf(list)
  listArea.scrollTop = 120
  const first = await screen.findByRole('heading', { level: 2, name: 'Gold Coast Prestige Cars' })
  scrollAreaOf(first).scrollTop = 300

  await userEvent.click(within(list).getByRole('button', { name: /Surf City Property Management/ }))

  const second = await screen.findByRole('heading', { level: 2, name: 'Surf City Property Management' })
  expect(scrollAreaOf(second).scrollTop).toBe(0)
  expect(scrollAreaOf(screen.getByRole('list', { name: 'Threads' }))).toBe(listArea)
  expect(listArea.scrollTop).toBe(120)
})

/** The part of the screen that scrolls on its own and holds `element`. */
function scrollAreaOf(element: HTMLElement): HTMLElement {
  const area = element.closest<HTMLElement>('[data-slot="scroll"]')
  if (area === null) throw new Error('Not inside a part that scrolls on its own')
  return area
}

test('A reply the Business sent shows when it was received, not as an approved email', async () => {
  const b04Reply: Schemas['Message'] = {
    kind: 'reply',
    at: '2026-12-22T08:10:00+10:00',
    subject: null,
    text: "We'd rather not hear from you again, thanks.",
    draft_id: null,
  }
  const b04Business: Schemas['Business'] = { ...threads[1]!.business, state: 'suppressed' }
  const b04EmailMessage: Schemas['Message'] = {
    kind: 'email',
    at: b04Email.approved_at,
    subject: b04Email.subject,
    text: b04Email.text,
    draft_id: 4,
  }
  stubApi({
    'GET /api/clients': clientList('perfect-score'),
    [`GET ${CLIENT}`]: json(200, { name: 'Perfect Score', tagline: 'ACL 562270' }),
    [`GET ${CLIENT}/runs`]: json(200, noRuns),
    [`GET ${CLIENT}/simulation`]: json(200, { dates: [], next_date: null, running: null }),
    [`GET ${CLIENT}/threads`]: json(200, [
      { ...threads[1]!, business: b04Business, message_count: 2, last_message: b04Reply },
    ]),
    [`GET ${CLIENT}/outbox`]: json(200, [b04Email]),
    [`GET ${CLIENT}/threads/B-04`]: json(200, {
      business: b04Business,
      messages: [b04EmailMessage, b04Reply],
      drafts: [
        { draft: { ...b01Draft, id: 4, thread: 'B-04', status: 'approved' }, run_date: '2026-12-21', reason: 'Eligible', body: b01Body },
      ],
      prospects: [],
      handoffs: [],
      unsubscribe_line: unsubscribeLine,
    } satisfies Schemas['Thread']),
  })

  renderApp('/clients/perfect-score/threads?filter=all&thread=B-04')

  const thread = await screen.findByRole('region', { name: 'Thread' })
  const reply = (await within(thread).findByText(/rather not hear from you/)).closest('article')!
  expect(reply).toHaveTextContent('Surf City Property Management · reply received')
  expect(reply).toHaveTextContent(`Received 22 Dec, ${time(b04Reply.at)}`)
  expect(reply).not.toHaveTextContent('Outbox')
  expect(within(thread).getAllByText(/in the Outbox/)).toHaveLength(1)
  expect(within(thread).getByText('Nothing is waiting for you on this Thread.')).toBeInTheDocument()
})

test("A Thread shows the Business's fields as its Client's rules file maps them", async () => {
  // A Client with its own column names: no type or postcode, but a category and a pcode.
  const tidewater = '/api/clients/tidewater'
  const business: Schemas['Business'] = { domain: 'baysiderealty.example', name: 'Bayside Realty', thread: 'T-101', state: 'claimed' }
  const draft: Schemas['Draft'] = { ...b01Draft, thread: 'T-101', business: 'Bayside Realty', recipient: 'sales@baysiderealty.example' }
  stubApi({
    'GET /api/clients': clientList('tidewater'),
    [`GET ${tidewater}`]: json(200, { name: 'Tidewater Home Loans', tagline: null }),
    [`GET ${tidewater}/runs`]: json(200, noRuns),
    [`GET ${tidewater}/simulation`]: json(200, { dates: [], next_date: null, running: null }),
    [`GET ${tidewater}/threads`]: json(200, [{ ...threads[0]!, business, waiting_draft: draft }]),
    [`GET ${tidewater}/outbox`]: json(200, []),
    [`GET ${tidewater}/threads/T-101`]: json(200, {
      business,
      messages: [],
      drafts: [{ draft, run_date: '2027-02-01', reason: 'Eligible', body: b01Body }],
      prospects: [
        {
          fields: [{ name: 'id', value: 'T-101' }, { name: 'business', value: 'Bayside Realty' }, { name: 'email', value: 'sales@baysiderealty.example' }, { name: 'category', value: 'real estate agent' }, { name: 'suburb', value: 'Brighton' }, { name: 'pcode', value: '3186' }],
          run_date: '2027-02-01',
          decision: { item_kind: 'prospect', item_id: 'T-101', subject: 'Bayside Realty', outcome: 'draft', rule: 'Passed all rules', reason: 'Eligible', failures: [] },
        },
      ],
      handoffs: [],
    }),
  })

  renderApp('/')

  expect(await screen.findByRole('heading', { level: 2, name: 'Bayside Realty' })).toBeInTheDocument()
  const details = screen.getByRole('heading', { name: 'Business' }).nextElementSibling as HTMLElement
  expect([...details.querySelectorAll('dt')].map((term) => term.textContent)).toEqual([
    'State',
    'Category',
    'Suburb',
    'Pcode',
    'Domain',
    'Prospects',
  ])
  expect(details).toHaveTextContent('real estate agent')
  expect(details).toHaveTextContent('3186')
})
