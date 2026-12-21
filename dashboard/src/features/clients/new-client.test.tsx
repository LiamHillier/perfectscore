import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { clientList, expectEveryScrollingPartToHoldItsContent, formats, json, renderApp, stubApi } from '@/test/harness'

const BRIEF = 'A bakery brief\n\nDay 1 is 2027-01-05.\n\n...'
const FACT_SHEET = 'fact,detail\nDelivery,Every morning before 7.\n'
const DAY_1_LIST = 'id,name,email,postcode\nH-1,Dock Cafe,hi@dock.example,2000\n'
const DAY_2_REPLIES = 'thread,received_at,message\nH-1,2027-01-06T09:00+11:00,Sounds good.\n'

const NO_LIST = 'No do-not-contact list found: the Client gets an empty one'

/** The brief's review by code: its data, word for word, with empty rules, identity and Skill. */
const byCode: Schemas['NewClientReview'] = {
  client: {
    folder: '',
    identity: { name: '', sender_name: '', sign_off: '', unsubscribe_line: '', first_email_subject: '', tagline: null },
    skill: { name: '', description: '', body: '' },
    rules: {
      columns: [
        { field: 'id', column: '' },
        { field: 'business', column: '' },
        { field: 'email', column: '' },
      ],
      field_rules: [],
      judgement_rules: [],
      first_email_leaves_out: [],
      handoff_topics: [],
      stop_keywords: [],
      promise_wording: [],
    },
    fact_sheet: FACT_SHEET,
    do_not_contact_list: 'email_domain,added\n',
    inbox: [
      { run_date: '2027-01-05', file: 'business list', text: DAY_1_LIST, day: 1, heading: 'DAY 1 NEW BUSINESSES' },
      { run_date: null, file: 'replies', text: DAY_2_REPLIES, day: 2, heading: 'DAY 2 REPLIES' },
    ],
  },
  unplaced: [{ text: 'name,phone\nAna,0400\n', line: 20, reason: 'Its header is none a Client’s files take' }],
  notices: [NO_LIST],
  problems: [],
  usage: null,
}

/** The brief's review with the Brief reader's proposal for the bakery: its rules, identity and
 * Skill, what reading the brief cost, and nothing that fails. */
const proposal: Schemas['NewClientReview'] = {
  ...byCode,
  client: {
    ...byCode.client,
    identity: {
      name: 'Harbour Bakery',
      sender_name: 'The Harbour Bakery team',
      sign_off: 'Warm regards, Harbour Bakery',
      unsubscribe_line: 'Reply stop and we will not write again.',
      first_email_subject: 'Fresh bread for your cafe',
      tagline: null,
    },
    skill: { name: 'harbour-bakery', description: 'How Harbour Bakery writes to cafes.', body: 'Write warmly.' },
    rules: {
      columns: [
        { field: 'id', column: 'id' },
        { field: 'business', column: 'name' },
        { field: 'email', column: 'email' },
        { field: 'postcode', column: 'postcode' },
      ],
      field_rules: [
        {
          name: 'Local',
          field: 'postcode',
          operator: 'in ranges',
          value: ['2000-2099'],
          reason: 'Postcode {value} is too far',
          withdraws_queued_draft: true,
        },
      ],
      judgement_rules: ['Skip a business that bakes its own bread.'],
      first_email_leaves_out: [],
      handoff_topics: ['prices'],
      stop_keywords: ['stop'],
      promise_wording: ['we guarantee'],
    },
  },
  usage: { model: 'claude-test-5', input_tokens: 3210, output_tokens: 1450, cost_usd: 0.0287 },
}

async function bodyOf(requests: Request[], key: string): Promise<unknown> {
  const request = requests.findLast((made) => `${made.method} ${new URL(made.url).pathname}` === key)
  expect(request, `${key} was not requested`).toBeDefined()
  return request!.clone().json()
}

test('Step one reads a pasted Brief; the review shows every part in the forms, each block with its date, and what Claude proposed', async () => {
  const requests = stubApi({
    'GET /api/clients': clientList('tidewater'),
    'GET /api/formats': formats(),
    'POST /api/briefs/propose': json(200, proposal),
    'POST /api/clients/check': json(200, []),
  })
  renderApp('/new-client')

  const box = await screen.findByRole('textbox', { name: 'Brief' })
  expect(screen.getByRole('button', { name: 'Start without a brief' })).toBeEnabled()
  expect(screen.getByRole('button', { name: 'Read brief' })).toBeDisabled()
  await userEvent.click(box)
  await userEvent.paste(BRIEF)
  await userEvent.click(screen.getByRole('button', { name: 'Read brief' }))

  expect(await screen.findByRole('region', { name: 'Identity' })).toBeInTheDocument()
  expect(await bodyOf(requests, 'POST /api/briefs/propose')).toEqual({ text: BRIEF })
  // What the Brief reader proposed, with the model, tokens and cost of reading the brief.
  const reader = screen.getByRole('region', { name: 'Brief reader' })
  expect(reader).toHaveTextContent('Proposed by Claude')
  expect(reader).toHaveTextContent('claude-test-5')
  expect(reader).toHaveTextContent('3,210 tokens in')
  expect(reader).toHaveTextContent('1,450 out')
  expect(reader).toHaveTextContent('$0.029')
  for (const part of ['Skill', 'Rules', 'Words and topics']) {
    expect(screen.getByRole('region', { name: part })).toBeInTheDocument()
  }
  const factSheet = screen.getByRole('region', { name: 'Fact sheet' })
  expect(within(factSheet).getByRole('textbox', { name: 'fact-sheet.csv' })).toHaveValue(FACT_SHEET)
  // Under each box, the rows it holds, read with its header.
  const facts = within(within(factSheet).getByRole('table', { name: 'Rows of fact-sheet.csv' })).getAllByRole('row')
  expect(facts.map((row) => row.textContent)).toEqual(['factdetail', 'DeliveryEvery morning before 7.'])
  // No do-not-contact list in the Brief: an empty one, with its header, and a notice saying so.
  const never = screen.getByRole('region', { name: 'Do-not-contact list' })
  expect(within(never).getByRole('textbox', { name: 'do-not-contact.csv' })).toHaveValue('email_domain,added\n')
  expect(screen.getByRole('status', { name: 'Notices' })).toHaveTextContent(NO_LIST)

  const inbox = screen.getByRole('region', { name: 'Inbox days' })
  const list = within(inbox).getByRole('group', { name: 'Business list, Day 1' })
  expect(within(list).getByLabelText('Date')).toHaveValue('2027-01-05')
  expect(within(list).getByRole('textbox', { name: 'prospects.csv' })).toHaveValue(DAY_1_LIST)
  expect(within(list).getByText('DAY 1 NEW BUSINESSES')).toBeInTheDocument()
  const replies = within(inbox).getByRole('group', { name: 'Replies, Day 2' })
  expect(within(replies).getByLabelText('Date')).toHaveValue('')
  expect(within(replies).getByText(/The brief gives no date for Day 2/)).toBeInTheDocument()

  const unplaced = screen.getByRole('region', { name: 'Not placed' })
  expect(within(unplaced).getByText(/Ana,0400/)).toBeInTheDocument()
  expect(within(unplaced).getByText(/line 20/)).toBeInTheDocument()

  // The rules, identity and Skill are the proposal's; the folder follows the name as it changes.
  const identity = screen.getByRole('region', { name: 'Identity' })
  const name = within(identity).getByRole('textbox', { name: 'Name' })
  expect(name).toHaveValue('Harbour Bakery')
  expect(within(identity).getByRole('textbox', { name: 'Sender' })).toHaveValue('The Harbour Bakery team')
  expect(within(screen.getByRole('region', { name: 'Skill' })).getByDisplayValue('Write warmly.')).toBeInTheDocument()
  const rules = screen.getByRole('region', { name: 'Rules' })
  expect(within(rules).getByRole('textbox', { name: 'Name' })).toHaveValue('Local')
  expect(within(rules).getByDisplayValue('Skip a business that bakes its own bread.')).toBeInTheDocument()
  expect(screen.getByRole('textbox', { name: 'Folder' })).toHaveValue('harbour-bakery')
  await userEvent.type(name, ' & Co.')
  expect(screen.getByRole('textbox', { name: 'Folder' })).toHaveValue('harbour-bakery-co')
  // Each box's Upload is a file input only a screen reader reaches.
  expectEveryScrollingPartToHoldItsContent()
})

test('A mapping error shows beside Rules and beside the list it names, and goes once a check after the fix passes', async () => {
  const user = userEvent.setup()
  const cause = "no column 'postcode'"
  const unmapped = {
    ...proposal,
    problems: [
      { part: 'rules', cause, file: 'inbox/2027-01-05/prospects.csv', inbox_file: null },
      { part: 'inbox', cause, file: 'inbox/2027-01-05/prospects.csv', inbox_file: 0 },
    ],
  } satisfies Schemas['NewClientReview']
  const requests = stubApi({
    'GET /api/clients': clientList('tidewater'),
    'GET /api/formats': formats(),
    'POST /api/briefs/propose': json(200, unmapped),
    'POST /api/clients/check': async (request) => {
      const sent = (await request.clone().json()) as Schemas['NewClient']
      const mapped = sent.rules.columns.find((each) => each.field === 'postcode')?.column
      return json(200, mapped === 'postcode' ? unmapped.problems : [])
    },
  })
  renderApp('/new-client')
  await user.click(await screen.findByRole('textbox', { name: 'Brief' }))
  await user.paste(BRIEF)
  await user.click(screen.getByRole('button', { name: 'Read brief' }))

  const rules = await screen.findByRole('region', { name: 'Rules' })
  expect(within(rules).getByRole('alert')).toHaveTextContent(`inbox/2027-01-05/prospects.csv: ${cause}`)
  const list = screen.getByRole('group', { name: 'Business list, Day 1' })
  expect(within(list).getByRole('alert')).toHaveTextContent(cause)

  const heading = within(rules).getByRole('textbox', { name: 'Column heading for postcode' })
  await user.clear(heading)
  await user.type(heading, 'pcode')

  // The Rules' message goes with the change; the list's once the check after it passes.
  expect(within(rules).queryByRole('alert')).not.toBeInTheDocument()
  await waitFor(() => expect(within(list).queryByRole('alert')).not.toBeInTheDocument())
  expect(await bodyOf(requests, 'POST /api/clients/check')).toMatchObject({
    rules: { columns: [{}, {}, {}, { field: 'postcode', column: 'pcode' }] },
  })
})

test('A check after a change shows what still fails beside its part', async () => {
  const user = userEvent.setup()
  stubApi({
    'GET /api/clients': clientList('tidewater'),
    'GET /api/formats': formats(),
    'POST /api/briefs/propose': json(200, proposal),
    'POST /api/clients/check': async (request) => {
      const sent = (await request.clone().json()) as Schemas['NewClient']
      return json(
        200,
        sent.identity.sender_name === ''
          ? [{ part: 'identity', cause: 'sender_name: String should have at least 1 character', file: 'identity.toml', inbox_file: null }]
          : [],
      )
    },
  })
  renderApp('/new-client')
  await user.click(await screen.findByRole('textbox', { name: 'Brief' }))
  await user.paste(BRIEF)
  await user.click(screen.getByRole('button', { name: 'Read brief' }))
  const identity = await screen.findByRole('region', { name: 'Identity' })
  expect(within(identity).queryByRole('alert')).not.toBeInTheDocument()

  await user.clear(within(identity).getByRole('textbox', { name: 'Sender' }))

  expect(await within(identity).findByRole('alert')).toHaveTextContent(
    'identity.toml: sender_name: String should have at least 1 character',
  )
  await user.type(within(identity).getByRole('textbox', { name: 'Sender' }), 'The bakery')
  await waitFor(() => expect(within(identity).queryByRole('alert')).not.toBeInTheDocument())
})

test.each([
  [502, 'the Brief reader gave no usable answer: it refused'],
  [503, '.env: no value for BRIEF_READER_MODEL, BRIEF_READER_INPUT_USD_PER_MTOK, BRIEF_READER_OUTPUT_USD_PER_MTOK'],
])('When the Brief reader cannot propose (%i), the review opens with the brief’s data and empty forms, and says why', async (status, detail) => {
  const requests = stubApi({
    'GET /api/clients': clientList('tidewater'),
    'GET /api/formats': formats(),
    'POST /api/briefs/propose': json(status, { detail }),
    'POST /api/briefs/review': json(200, byCode),
  })
  renderApp('/new-client')
  await userEvent.click(await screen.findByRole('textbox', { name: 'Brief' }))
  await userEvent.paste(BRIEF)
  await userEvent.click(screen.getByRole('button', { name: 'Read brief' }))

  const reader = await screen.findByRole('region', { name: 'Brief reader' })
  expect(within(reader).getByRole('alert')).toHaveTextContent('Claude could not propose the setup')
  expect(within(reader).getByRole('alert')).toHaveTextContent(detail)
  expect(await bodyOf(requests, 'POST /api/briefs/review')).toEqual({ text: BRIEF })
  const factSheet = screen.getByRole('region', { name: 'Fact sheet' })
  expect(within(factSheet).getByRole('textbox', { name: 'fact-sheet.csv' })).toHaveValue(FACT_SHEET)
  const list = screen.getByRole('group', { name: 'Business list, Day 1' })
  expect(within(list).getByRole('textbox', { name: 'prospects.csv' })).toHaveValue(DAY_1_LIST)
  const identity = screen.getByRole('region', { name: 'Identity' })
  expect(within(identity).getByRole('textbox', { name: 'Name' })).toHaveValue('')
  expect(within(screen.getByRole('region', { name: 'Rules' })).queryByRole('textbox', { name: 'Name' })).not.toBeInTheDocument()
})

/** The API for the Client made: its screens answered as a new Client's would be. */
function madeClient(client: string, name: string): Parameters<typeof stubApi>[0] {
  const at = `/api/clients/${client}`
  return {
    [`GET ${at}`]: json(200, { name, tagline: null }),
    [`GET ${at}/threads`]: json(200, []),
    [`GET ${at}/outbox`]: json(200, []),
    [`GET ${at}/runs`]: json(200, { runs: [], outside_runs: [] }),
    [`GET ${at}/simulation`]: json(200, { dates: [], next_date: null, running: null }),
    [`GET ${at}/setup`]: json(200, {
      identity: { name, sender_name: 'The desk', sign_off: 'The desk', unsubscribe_line: 'Reply stop.', first_email_subject: 'Hello', tagline: null },
      skill: { name: 'writing', description: 'How to write.', body: 'Short.' },
      rules: { columns: [], field_rules: [], judgement_rules: [], first_email_leaves_out: [], handoff_topics: [], stop_keywords: [], promise_wording: [] },
      guarantees: ['A Stop is permanent.'],
      fact_sheet: { as_at: null, facts: [] },
      never_contact: [],
      problems: [],
    }),
    [`GET ${at}/setup/files`]: json(200, { fact_sheet: null, do_not_contact_list: null, inbox_days: [], new_date: null }),
  }
}

test('A refused Create shows each reason beside its part and keeps everything; once fixed, Create opens the new Client', async () => {
  let made = false
  const refusal: Schemas['CreateRefusal'] = {
    detail: 'Not created: identity.toml: sender_name: String should have at least 1 character (and 1 more)',
    problems: [
      { part: 'identity', cause: 'sender_name: String should have at least 1 character', file: 'identity.toml', inbox_file: null },
      { part: 'inbox', cause: 'It has no date: give the date it arrives on', file: null, inbox_file: 1 },
    ],
  }
  const requests = stubApi({
    'GET /api/clients': () =>
      made ? clientList('tidewater', { client: 'harbour-bakery', name: 'Harbour Bakery' }) : clientList('tidewater'),
    'GET /api/formats': formats(),
    'POST /api/briefs/propose': json(503, { detail: '.env: no value for BRIEF_READER_MODEL' }),
    'POST /api/briefs/review': json(200, byCode),
    // The check after each change finds what Create would refuse.
    'POST /api/clients/check': async (request) => {
      const sent = (await request.clone().json()) as Schemas['NewClient']
      return json(
        200,
        refusal.problems.filter((problem) =>
          problem.part === 'identity' ? sent.identity.sender_name === '' : sent.inbox?.[1]?.run_date === null,
        ),
      )
    },
    'POST /api/clients': () => {
      if (requests.filter((made) => made.method === 'POST' && new URL(made.url).pathname === '/api/clients').length === 1) {
        return json(422, refusal)
      }
      made = true
      return json(201, { client: 'harbour-bakery', name: 'Harbour Bakery', tagline: null, problem: null })
    },
    ...madeClient('harbour-bakery', 'Harbour Bakery'),
  })
  const { router } = renderApp('/new-client')
  await userEvent.click(await screen.findByRole('textbox', { name: 'Brief' }))
  await userEvent.paste(BRIEF)
  await userEvent.click(screen.getByRole('button', { name: 'Read brief' }))
  const identity = await screen.findByRole('region', { name: 'Identity' })
  await userEvent.type(within(identity).getByRole('textbox', { name: 'Name' }), 'Harbour Bakery')

  await userEvent.click(screen.getByRole('button', { name: 'Create' }))

  const create = screen.getByRole('region', { name: 'Create' })
  expect(await within(create).findByRole('alert')).toHaveTextContent('Not created · nothing was written')
  expect(within(identity).getByRole('alert')).toHaveTextContent('identity.toml: sender_name: String should have at least 1 character')
  const replies = screen.getByRole('group', { name: 'Replies, Day 2' })
  expect(within(replies).getByRole('alert')).toHaveTextContent('It has no date')
  expect(within(screen.getByRole('group', { name: 'Business list, Day 1' })).queryByRole('alert')).not.toBeInTheDocument()
  // Everything typed is kept.
  expect(within(identity).getByRole('textbox', { name: 'Name' })).toHaveValue('Harbour Bakery')
  expect(await bodyOf(requests, 'POST /api/clients')).toMatchObject({
    folder: 'harbour-bakery',
    identity: { name: 'Harbour Bakery', sender_name: '' },
    fact_sheet: FACT_SHEET,
    do_not_contact_list: 'email_domain,added\n',
    inbox: [
      { run_date: '2027-01-05', file: 'business list', text: DAY_1_LIST },
      { run_date: null, file: 'replies', text: DAY_2_REPLIES },
    ],
  })

  // Fixing a part takes its message away.
  await userEvent.type(within(identity).getByRole('textbox', { name: 'Sender' }), 'The bakery')
  expect(within(identity).queryByRole('alert')).not.toBeInTheDocument()
  await userEvent.type(within(replies).getByLabelText('Date'), '2027-01-06')
  expect(within(replies).queryByRole('alert')).not.toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'Create' }))

  await waitFor(() => expect(router.state.location.pathname).toBe('/clients/harbour-bakery/setup'))
  expect(await screen.findByRole('heading', { level: 1, name: 'Setup' })).toBeInTheDocument()
  expect(await bodyOf(requests, 'POST /api/clients')).toMatchObject({
    identity: { sender_name: 'The bakery' },
    inbox: [{ run_date: '2027-01-05' }, { run_date: '2027-01-06' }],
  })
  const clients = within(screen.getByRole('navigation', { name: 'Main' })).getByRole('group', { name: 'Clients' })
  expect(await within(clients).findByRole('link', { name: /Harbour Bakery/ })).toHaveAttribute('aria-current', 'page')
})

test('Leaving the review asks first and saves nothing; Cancel stays on it', async () => {
  const requests = stubApi({
    'GET /api/clients': clientList({ client: 'tidewater', name: 'Tidewater Home Loans' }),
    'GET /api/formats': formats(),
    'POST /api/briefs/review': json(200, { ...byCode, client: { ...byCode.client, fact_sheet: 'fact,detail\n', inbox: [] }, unplaced: [], notices: [] }),
    'POST /api/clients/check': json(200, []),
    ...madeClient('tidewater', 'Tidewater Home Loans'),
  })
  const { router } = renderApp('/new-client')
  await userEvent.click(await screen.findByRole('button', { name: 'Start without a brief' }))
  const identity = await screen.findByRole('region', { name: 'Identity' })
  await userEvent.type(within(identity).getByRole('textbox', { name: 'Name' }), 'Harbour Bakery')
  const nav = screen.getByRole('navigation', { name: 'Main' })

  await userEvent.click(within(nav).getByRole('link', { name: /Tidewater Home Loans/ }))

  const asking = await screen.findByRole('alertdialog', { name: 'Leave without creating the Client?' })
  await userEvent.click(within(asking).getByRole('button', { name: /Cancel/ }))
  expect(router.state.location.pathname).toBe('/new-client')
  expect(within(identity).getByRole('textbox', { name: 'Name' })).toHaveValue('Harbour Bakery')

  await userEvent.click(within(nav).getByRole('link', { name: /Tidewater Home Loans/ }))
  const again = await screen.findByRole('alertdialog', { name: 'Leave without creating the Client?' })
  await userEvent.click(within(again).getByRole('button', { name: /Leave/ }))

  await waitFor(() => expect(router.state.location.pathname).toBe('/clients/tidewater/threads'))
  // Reviewing and checking write nothing; nothing was created.
  expect(requests.some((made) => made.method === 'POST' && new URL(made.url).pathname === '/api/clients')).toBe(false)
})
