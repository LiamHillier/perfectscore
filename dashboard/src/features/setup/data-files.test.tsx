import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { clientList, formats, json, renderApp, stubApi } from '@/test/harness'

const CLIENT = '/api/clients/tidewater'

const setup: Schemas['Setup'] = {
  identity: {
    name: 'Tidewater Home Loans',
    sender_name: 'The Tidewater desk',
    sign_off: 'Regards,\nTidewater lending desk',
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
    handoff_topics: ['rates'],
    stop_keywords: ['no thanks'],
    promise_wording: [],
  },
  guarantees: ['A Stop is permanent.'],
  fact_sheet: {
    as_at: '2027-02-02',
    facts: [
      {
        name: 'Response time',
        detail: 'We contact a referred buyer within 2 business days.',
        changed_on: '2027-02-02',
        was: 'We contact a referred buyer within one business day.',
      },
    ],
  },
  never_contact: [{ domain: 'rivalhomes.example', source: 'do-not-contact list', since: null }],
  problems: [],
}

const FACT_SHEET = 'fact,detail\nResponse time,We contact a referred buyer within one business day.\n'
const DO_NOT_CONTACT = 'email_domain\nrivalhomes.example\n'
const DAY_1_LIST = 'id,agency,category,pcode,mail\nT-101,Bayside Realty,real estate agent,3186,hi@bayside.example\n'
const DAY_2_REPLIES = 'thread,received_at,message\nT-101,2027-02-02T09:00+11:00,Sounds useful.\n'

const files: Schemas['DataFiles'] = {
  fact_sheet: { text: FACT_SHEET, rows: 1 },
  do_not_contact_list: { text: DO_NOT_CONTACT, rows: 1 },
  inbox_days: [
    { run_date: '2027-02-01', already_run: true, files: { 'business list': { text: DAY_1_LIST, rows: 8 } } },
    {
      run_date: '2027-02-02',
      already_run: false,
      files: {
        'business list': { text: DAY_1_LIST, rows: 2 },
        'fact changes': { text: 'fact,new detail\n', rows: 1 },
        replies: { text: DAY_2_REPLIES, rows: 2 },
      },
    },
  ],
  new_date: '2027-02-03',
}

function answer(extra: Record<string, Response | ((request: Request) => Response)> = {}) {
  return stubApi({
    'GET /api/clients': clientList('tidewater'),
    'GET /api/formats': formats(),
    [`GET ${CLIENT}`]: json(200, { name: 'Tidewater Home Loans', tagline: null }),
    [`GET ${CLIENT}/threads`]: json(200, []),
    [`GET ${CLIENT}/outbox`]: json(200, []),
    [`GET ${CLIENT}/runs`]: json(200, { runs: [], outside_runs: [] }),
    [`GET ${CLIENT}/simulation`]: json(200, { dates: ['2027-02-01', '2027-02-02'], next_date: '2027-02-02', running: null }),
    [`GET ${CLIENT}/setup`]: json(200, setup),
    [`GET ${CLIENT}/setup/files`]: json(200, files),
    ...extra,
  })
}

const saved = () => new Response(null, { status: 204 })

async function bodyOf(requests: Request[], key: string): Promise<unknown> {
  const request = requests.find((made) => `${made.method} ${new URL(made.url).pathname}` === key)
  expect(request, `${key} was not requested`).toBeDefined()
  return request!.clone().json()
}

test('The Fact sheet is edited in place: its file in a box, saved as typed', async () => {
  const requests = answer({ [`POST ${CLIENT}/setup/text`]: saved() })
  renderApp('/clients/tidewater/setup')

  const section = await screen.findByRole('region', { name: 'Fact sheet' })
  expect(within(section).queryByRole('textbox')).not.toBeInTheDocument()
  await userEvent.click(within(section).getByRole('button', { name: 'Edit' }))

  const box = within(section).getByRole('textbox', { name: 'fact-sheet.csv' })
  expect(box).toHaveValue(FACT_SHEET)
  await userEvent.clear(box)
  await userEvent.type(box, 'fact,detail{enter}Response time,Within a day.{enter}')
  // Under the box, the rows it holds, read with its header.
  const rows = within(within(section).getByRole('table', { name: 'Rows of fact-sheet.csv' })).getAllByRole('row')
  expect(rows.map((row) => row.textContent)).toEqual(['factdetail', 'Response timeWithin a day.'])
  await userEvent.click(within(section).getByRole('button', { name: 'Save' }))

  await waitFor(() => expect(within(section).queryByRole('textbox')).not.toBeInTheDocument())
  expect(await bodyOf(requests, `POST ${CLIENT}/setup/text`)).toEqual({
    part: 'fact sheet',
    text: 'fact,detail\nResponse time,Within a day.\n',
  })
  // The Fact sheet in force still shows, with its change.
  expect(within(section).getByRole('row', { name: /Response time/ })).toHaveTextContent('Was: We contact')
})

test('A refused save shows the reason beside the buttons and keeps the text', async () => {
  answer({
    [`POST ${CLIENT}/setup/text`]: json(422, {
      detail:
        'C:\\work\\clients\\tidewater\\fact-sheet.csv: line 2 has more fields than the header; a detail holding a comma must be in double quotes',
      path: 'clients/tidewater/fact-sheet.csv',
      cause: 'line 2 has more fields than the header; a detail holding a comma must be in double quotes',
    }),
  })
  renderApp('/clients/tidewater/setup')

  const section = await screen.findByRole('region', { name: 'Fact sheet' })
  await userEvent.click(within(section).getByRole('button', { name: 'Edit' }))
  const box = within(section).getByRole('textbox', { name: 'fact-sheet.csv' })
  await userEvent.type(box, 'Cost,Nothing, ever{enter}')
  await userEvent.click(within(section).getByRole('button', { name: 'Save' }))

  const refusal = await within(section).findByRole('alert')
  expect(refusal).toHaveTextContent('Not saved · the file is unchanged')
  expect(refusal).toHaveTextContent(
    'clients/tidewater/fact-sheet.csv: line 2 has more fields than the header; a detail holding a comma must be in double quotes',
  )
  expect(refusal).not.toHaveTextContent('C:\\work')
  expect(box).toHaveValue(`${FACT_SHEET}Cost,Nothing, ever\n`)

  await userEvent.click(within(section).getByRole('button', { name: 'Cancel' }))
  expect(within(section).queryByRole('textbox')).not.toBeInTheDocument()
})

test('The do-not-contact list in Never contact is filled from an uploaded file', async () => {
  const requests = answer({ [`POST ${CLIENT}/setup/text`]: saved() })
  renderApp('/clients/tidewater/setup')

  const section = await screen.findByRole('region', { name: 'Never contact' })
  await userEvent.click(within(section).getByRole('button', { name: 'Edit' }))
  expect(within(section).getByRole('heading', { name: 'Do-not-contact list' })).toBeInTheDocument()
  const uploaded = 'email_domain,added\nrivalhomes.example,2027-01-10\nharbour.example,\n'
  await userEvent.upload(
    within(section).getByLabelText('Upload do-not-contact.csv'),
    new File([uploaded], 'dnc.csv', { type: 'text/csv' }),
  )

  await waitFor(() =>
    expect(within(section).getByRole('textbox', { name: 'do-not-contact.csv' })).toHaveValue(uploaded),
  )
  await userEvent.click(within(section).getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(within(section).queryByRole('textbox')).not.toBeInTheDocument())
  expect(await bodyOf(requests, `POST ${CLIENT}/setup/text`)).toEqual({ part: 'do-not-contact list', text: uploaded })
})

test('Inbox days lists every date with its files and whether it has been run', async () => {
  answer()
  renderApp('/clients/tidewater/setup')

  const section = await screen.findByRole('region', { name: 'Inbox days' })
  const rows = within(section).getAllByRole('row').slice(1)
  expect(rows.map((row) => row.textContent)).toEqual([
    '1 Feb 20278 rows——Run',
    '2 Feb 20272 rows1 row2 rowsNot run yetChange',
  ])
  expect(within(rows[0]!).queryByRole('button')).not.toBeInTheDocument()
})

test('"Add a date" starts the day after the last, saves the files given, and is offered to run next', async () => {
  let added = false
  const requests = answer({
    [`POST ${CLIENT}/setup/inbox`]: () => {
      added = true
      return saved()
    },
    [`GET ${CLIENT}/simulation`]: () =>
      json(200, {
        dates: ['2027-02-01', '2027-02-02', ...(added ? ['2027-02-03'] : [])],
        next_date: added ? '2027-02-03' : null,
        running: null,
      }),
  })
  renderApp('/clients/tidewater/setup')
  const simulation = await screen.findByRole('region', { name: 'Simulation' })
  expect(
    await within(simulation).findByRole('button', { name: 'Run 2 Feb 2027 again without the Fact sheet' }),
  ).toBeInTheDocument()

  const section = await screen.findByRole('region', { name: 'Inbox days' })
  await userEvent.click(within(section).getByRole('button', { name: 'Add a date' }))
  expect(within(section).getByLabelText('Date')).toHaveValue('2027-02-03')
  const list = 'id,agency,category,pcode,mail\nT-120,Harbour Homes,real estate agent,3000,hi@harbour.example\n'
  await userEvent.upload(
    within(section).getByLabelText('Upload prospects.csv'),
    new File([list], 'day-3.csv', { type: 'text/csv' }),
  )
  await waitFor(() =>
    expect(within(section).getByRole('textbox', { name: 'prospects.csv' })).toHaveValue(list),
  )
  await userEvent.click(within(section).getByRole('button', { name: 'Save' }))

  await waitFor(() => expect(within(section).queryByLabelText('Date')).not.toBeInTheDocument())
  expect(await bodyOf(requests, `POST ${CLIENT}/setup/inbox`)).toEqual({
    files: [{ run_date: '2027-02-03', file: 'business list', text: list }],
  })
  // Every screen's data is read again: the simulation offers the new date next.
  expect(await within(simulation).findByRole('button', { name: 'Run 3 Feb 2027' })).toBeInTheDocument()
})

test('A date not yet run is changed in place, and an emptied box removes its file', async () => {
  const requests = answer({ [`POST ${CLIENT}/setup/inbox/2027-02-02`]: saved() })
  renderApp('/clients/tidewater/setup')

  const section = await screen.findByRole('region', { name: 'Inbox days' })
  const row = within(section).getByRole('row', { name: /2 Feb 2027/ })
  await userEvent.click(within(row).getByRole('button', { name: 'Change' }))
  const replies = within(section).getByRole('textbox', { name: 'replies.csv' })
  expect(replies).toHaveValue(DAY_2_REPLIES)
  await userEvent.clear(replies)
  await userEvent.click(within(section).getByRole('button', { name: 'Save' }))

  await waitFor(() => expect(within(section).queryByRole('textbox')).not.toBeInTheDocument())
  expect(await bodyOf(requests, `POST ${CLIENT}/setup/inbox/2027-02-02`)).toEqual({
    files: { 'business list': DAY_1_LIST, 'fact changes': 'fact,new detail\n', replies: null },
  })
})
