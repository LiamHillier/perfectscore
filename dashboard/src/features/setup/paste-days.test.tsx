import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { clientList, json, renderApp, stubApi } from '@/test/harness'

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

const split: Schemas['SplitBrief'] = {
  blocks: [
    { kind: 'business list', text: DAY_3_LIST, line: 2, heading: 'DAY 3 NEW BUSINESSES', day: 3, run_date: '2027-02-03' },
    { kind: 'replies', text: DAY_3_REPLIES, line: 6, heading: 'DAY 3 REPLIES', day: 3, run_date: '2027-02-03' },
    { kind: 'fact sheet', text: 'fact,detail\nHours,Nine to five.\n', line: 9, heading: 'FACT SHEET', day: null, run_date: null },
    { kind: 'business list', text: DAY_4_LIST, line: 13, heading: 'DAY 4 NEW BUSINESSES', day: 4, run_date: '2027-02-04' },
  ],
  unplaced: [],
}

function answer(extra: Parameters<typeof stubApi>[0]) {
  return stubApi({
    'GET /api/clients': clientList('tidewater'),
    [`GET ${CLIENT}`]: json(200, { name: 'Tidewater Home Loans', tagline: null }),
    [`GET ${CLIENT}/threads`]: json(200, []),
    [`GET ${CLIENT}/outbox`]: json(200, []),
    [`GET ${CLIENT}/runs`]: json(200, { runs: [], outside_runs: [] }),
    [`GET ${CLIENT}/simulation`]: json(200, { dates: ['2027-02-01', '2027-02-02'], next_date: null, running: null }),
    [`GET ${CLIENT}/setup`]: json(200, setup),
    [`GET ${CLIENT}/setup/files`]: json(200, files),
    'POST /api/briefs/split': json(200, split),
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

test('Paste days places each block with the splitter, dates an undated day after the last, and saves each date', async () => {
  const saved = () => new Response(null, { status: 204 })
  const requests = answer({
    [`POST ${CLIENT}/setup/inbox/2027-02-03`]: saved(),
    [`POST ${CLIENT}/setup/inbox/2027-02-04`]: saved(),
  })

  const inbox = await placeTheFragment()

  const list = await within(inbox).findByRole('group', { name: 'Business list, Day 3' })
  expect(await bodiesOf(requests, 'POST', '/api/briefs/split')).toEqual([
    ['/api/briefs/split', { text: FRAGMENT, undated_from: '2027-02-03' }],
  ])
  expect(within(list).getByLabelText('Date')).toHaveValue('2027-02-03')
  expect(within(inbox).getByRole('group', { name: 'Business list, Day 4' })).toBeInTheDocument()
  // A Fact sheet in the fragment is listed, not saved.
  expect(within(inbox).getByText(/A Fact sheet: replace it in its own section/)).toBeInTheDocument()

  await userEvent.click(within(inbox).getByRole('button', { name: 'Save' }))

  await waitFor(() => expect(within(inbox).queryByRole('group', { name: 'Business list, Day 3' })).not.toBeInTheDocument())
  expect(await bodiesOf(requests, 'POST', `${CLIENT}/setup/inbox`)).toEqual([
    [`${CLIENT}/setup/inbox/2027-02-03`, { files: { 'business list': DAY_3_LIST, replies: DAY_3_REPLIES } }],
    [`${CLIENT}/setup/inbox/2027-02-04`, { files: { 'business list': DAY_4_LIST } }],
  ])
})

test('A date already in the inbox is refused before anything is saved, and the dates can be changed', async () => {
  const requests = answer({})
  const inbox = await placeTheFragment()
  const day4 = await within(inbox).findByRole('group', { name: 'Business list, Day 4' })
  const date = within(day4).getByLabelText('Date')
  await userEvent.clear(date)
  await userEvent.type(date, '2027-02-02')

  await userEvent.click(within(inbox).getByRole('button', { name: 'Save' }))

  expect(await within(inbox).findByRole('alert')).toHaveTextContent('2 Feb 2027 is already an inbox date')
  expect(await bodiesOf(requests, 'POST', `${CLIENT}/setup/inbox`)).toEqual([])
})
