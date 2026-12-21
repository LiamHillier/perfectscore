import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { clientList, json, renderApp, stubApi } from '@/test/harness'

const BRIEF = 'A bakery brief\n\nDay 1 is 2027-01-05.\n\n...'
const FACT_SHEET = 'fact,detail\nDelivery,Every morning before 7.\n'
const DAY_1_LIST = 'id,name,email,postcode\nH-1,Dock Cafe,hi@dock.example,2000\n'
const DAY_2_REPLIES = 'thread,received_at,message\nH-1,2027-01-06T09:00+11:00,Sounds good.\n'

const split: Schemas['SplitBrief'] = {
  blocks: [
    { kind: 'business list', text: DAY_1_LIST, line: 6, heading: 'DAY 1 NEW BUSINESSES', day: 1, run_date: '2027-01-05' },
    { kind: 'fact sheet', text: FACT_SHEET, line: 10, heading: 'FACT SHEET', day: null, run_date: null },
    { kind: 'replies', text: DAY_2_REPLIES, line: 14, heading: 'DAY 2 REPLIES', day: 2, run_date: null },
  ],
  unplaced: [{ text: 'name,phone\nAna,0400\n', line: 20, reason: 'Its header is none a Client’s files take' }],
}

async function bodyOf(requests: Request[], key: string): Promise<unknown> {
  const request = requests.findLast((made) => `${made.method} ${new URL(made.url).pathname}` === key)
  expect(request, `${key} was not requested`).toBeDefined()
  return request!.clone().json()
}

test('Step one reads a pasted Brief; the review shows every part in the forms, each block with its date', async () => {
  const requests = stubApi({
    'GET /api/clients': clientList('tidewater'),
    'POST /api/briefs/split': json(200, split),
  })
  renderApp('/new-client')

  const box = await screen.findByRole('textbox', { name: 'Brief' })
  expect(screen.getByRole('button', { name: 'Start without a brief' })).toBeEnabled()
  expect(screen.getByRole('button', { name: 'Read brief' })).toBeDisabled()
  await userEvent.click(box)
  await userEvent.paste(BRIEF)
  await userEvent.click(screen.getByRole('button', { name: 'Read brief' }))

  expect(await screen.findByRole('region', { name: 'Identity' })).toBeInTheDocument()
  expect(await bodyOf(requests, 'POST /api/briefs/split')).toEqual({ text: BRIEF })
  for (const part of ['Skill', 'Rules', 'Words and topics']) {
    expect(screen.getByRole('region', { name: part })).toBeInTheDocument()
  }
  const factSheet = screen.getByRole('region', { name: 'Fact sheet' })
  expect(within(factSheet).getByRole('textbox', { name: 'fact-sheet.csv' })).toHaveValue(FACT_SHEET)
  // No do-not-contact list in the Brief: an empty one, with its header.
  const never = screen.getByRole('region', { name: 'Do-not-contact list' })
  expect(within(never).getByRole('textbox', { name: 'do-not-contact.csv' })).toHaveValue('email_domain,added\n')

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

  // The rules, identity and Skill start empty; the folder follows the name as it is typed.
  const identity = screen.getByRole('region', { name: 'Identity' })
  await userEvent.type(within(identity).getByRole('textbox', { name: 'Name' }), 'Harbour Bakery & Co.')
  expect(screen.getByRole('textbox', { name: 'Folder' })).toHaveValue('harbour-bakery-co')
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
    'POST /api/briefs/split': json(200, split),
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
  expect(requests.some((made) => made.method === 'POST')).toBe(false)
})
