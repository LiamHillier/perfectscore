import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { clientList, formats, json, renderApp, stubApi } from '@/test/harness'

const CLIENT = '/api/clients/tidewater'
const FRAGMENT = 'DAY 3 NEW BUSINESSES\n...\n\nDAY 3 REPLIES\n...\n\nDAY 4 NEW BUSINESSES\n...'
const DAY_3_LIST = 'id,agency,mail\nT-201,Dock Realty,hi@dock.example\n'
const DAY_3_REPLIES = 'thread,received_at,message\nT-101,2027-02-03T09:00+11:00,Sounds good.\n'
const DAY_4_LIST = 'id,agency,mail\nT-202,Quay Realty,hi@quay.example\n'

const setup: Schemas['Setup'] = {
  identity: {
    name: 'Tidewater Home Loans',
    sender_name: 'The Tidewater desk',
    sign_off: 'Regards',
    unsubscribe_line: 'Reply no thanks and we will not write again.',
    first_email_subject: 'A note from Tidewater Home Loans',
    tagline: null,
  },
  skill: { name: 'tidewater-referrals', description: 'How Tidewater writes.', body: 'Keep it short.' },
  rules: {
    columns: [],
    field_rules: [],
    judgement_rules: [],
    first_email_leaves_out: [],
    handoff_topics: [],
    stop_keywords: [],
    promise_wording: [],
  },
  guarantees: ['A Stop is permanent.'],
  fact_sheet: { as_at: null, facts: [] },
  never_contact: [],
  problems: [],
}

const files: Schemas['DataFiles'] = {
  fact_sheet: { text: 'fact,detail\n', rows: 0 },
  do_not_contact_list: { text: 'email_domain\n', rows: 0 },
  inbox_days: [
    { run_date: '2027-02-01', already_run: true, files: { 'business list': { text: DAY_3_LIST, rows: 1 } } },
    { run_date: '2027-02-02', already_run: true, files: { replies: { text: DAY_3_REPLIES, rows: 1 } } },
  ],
  new_date: '2027-02-03',
}

const placed: Schemas['PlacedDays'] = {
  files: [
    { run_date: '2027-02-03', file: 'business list', text: DAY_3_LIST, day: 3, heading: 'DAY 3 NEW BUSINESSES' },
    { run_date: '2027-02-03', file: 'replies', text: DAY_3_REPLIES, day: 3, heading: 'DAY 3 REPLIES' },
    { run_date: '2027-02-04', file: 'business list', text: DAY_4_LIST, day: 4, heading: 'DAY 4 NEW BUSINESSES' },
  ],
  not_saved: [{ line: 9, why: 'A Fact sheet: replace it in its own section' }],
  problems: [],
}

function answer(extra: Parameters<typeof stubApi>[0]) {
  return stubApi({
    'GET /api/clients': clientList('tidewater'),
    'GET /api/formats': formats(),
    [`GET ${CLIENT}`]: json(200, { name: 'Tidewater Home Loans', tagline: null }),
    [`GET ${CLIENT}/threads`]: json(200, []),
    [`GET ${CLIENT}/outbox`]: json(200, []),
    [`GET ${CLIENT}/runs`]: json(200, { runs: [], outside_runs: [] }),
    [`GET ${CLIENT}/simulation`]: json(200, { dates: ['2027-02-01', '2027-02-02'], next_date: null, running: null }),
    [`GET ${CLIENT}/setup`]: json(200, setup),
    [`GET ${CLIENT}/setup/files`]: json(200, files),
    [`POST ${CLIENT}/setup/inbox/place`]: json(200, placed),
    ...extra,
  })
}

async function bodiesOf(requests: Request[], method: string, start: string): Promise<[string, unknown][]> {
  const made = requests.filter((request) => request.method === method && new URL(request.url).pathname.startsWith(start))
  return Promise.all(made.map(async (request) => [new URL(request.url).pathname, await request.clone().json()] as [string, unknown]))
}

async function placeTheFragment() {
  renderApp('/clients/tidewater/setup')
  const inbox = await screen.findByRole('region', { name: 'Inbox days' })
  await userEvent.click(within(inbox).getByRole('button', { name: 'Paste days' }))
  await userEvent.click(within(inbox).getByRole('textbox', { name: 'Days, as the brief gives them' }))
  await userEvent.paste(FRAGMENT)
  await userEvent.click(within(inbox).getByRole('button', { name: 'Place' }))
  return inbox
}

test('Paste days shows the days as the API places them and adds every date at once', async () => {
  const requests = answer({ [`POST ${CLIENT}/setup/inbox`]: new Response(null, { status: 204 }) })

  const inbox = await placeTheFragment()

  const list = await within(inbox).findByRole('group', { name: 'Business list, Day 3' })
  expect(await bodiesOf(requests, 'POST', `${CLIENT}/setup/inbox/place`)).toEqual([
    [`${CLIENT}/setup/inbox/place`, { text: FRAGMENT }],
  ])
  expect(within(list).getByLabelText('Date')).toHaveValue('2027-02-03')
  expect(within(inbox).getByRole('group', { name: 'Business list, Day 4' })).toBeInTheDocument()
  // A Fact sheet in the fragment is listed, not saved.
  expect(within(inbox).getByText(/A Fact sheet: replace it in its own section/)).toBeInTheDocument()

  await userEvent.click(within(inbox).getByRole('button', { name: 'Save' }))

  await waitFor(() => expect(within(inbox).queryByRole('group', { name: 'Business list, Day 3' })).not.toBeInTheDocument())
  expect(await bodiesOf(requests, 'POST', `${CLIENT}/setup/inbox`)).toEqual([
    [`${CLIENT}/setup/inbox/place`, { text: FRAGMENT }],
    [`${CLIENT}/setup/inbox`, { files: placed.files }],
  ])
})

test('A file the API cannot save where it placed it says why, until its date changes', async () => {
  answer({
    [`POST ${CLIENT}/setup/inbox/place`]: json(200, {
      ...placed,
      problems: [{ file: 2, cause: '2027-02-04 is already an inbox date: change its files in its row' }],
    }),
  })
  const inbox = await placeTheFragment()
  const day4 = await within(inbox).findByRole('group', { name: 'Business list, Day 4' })
  expect(within(day4).getByRole('alert')).toHaveTextContent('2027-02-04 is already an inbox date: change its files in its row')

  const date = within(day4).getByLabelText('Date')
  await userEvent.clear(date)
  await userEvent.type(date, '2027-02-05')

  expect(within(day4).queryByRole('alert')).not.toBeInTheDocument()
})

test('Adding refused by the API shows its reason and saves nothing', async () => {
  answer({
    [`POST ${CLIENT}/setup/inbox`]: json(409, { detail: '2027-02-02 is already an inbox date: change its files in its row' }),
  })
  const inbox = await placeTheFragment()
  await within(inbox).findByRole('group', { name: 'Business list, Day 4' })

  await userEvent.click(within(inbox).getByRole('button', { name: 'Save' }))

  expect(await within(inbox).findByRole('alert')).toHaveTextContent('2027-02-02 is already an inbox date: change its files in its row')
  expect(within(inbox).getByRole('group', { name: 'Business list, Day 4' })).toBeInTheDocument()
})
