import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { clientList, expectEveryScrollingPartToHoldItsContent, formats, json, renderApp, stubApi } from '@/test/harness'

const CLIENT = '/api/clients/tidewater'

const setup: Schemas['Setup'] = {
  identity: {
    name: 'Tidewater Home Loans',
    sender_name: 'The Tidewater desk',
    sign_off: 'Regards,\nTidewater lending desk',
    unsubscribe_line: 'Reply no thanks and we will not write again.',
    first_email_subject: 'A note from Tidewater Home Loans',
    tagline: 'ACL 100200',
  },
  skill: {
    name: 'tidewater-referrals',
    description: 'How Tidewater writes to agents who could refer buyers.',
    body: '# Writing for Tidewater\n\nKeep it short. Never quote a rate.',
  },
  rules: {
    columns: [
      { field: 'id', column: 'ref' },
      { field: 'business', column: 'company' },
      { field: 'email', column: 'mail' },
      { field: 'category', column: 'category' },
      { field: 'pcode', column: 'pcode' },
    ],
    field_rules: [
      {
        name: 'Agents only',
        field: 'category',
        operator: 'is one of',
        value: ['real estate agent', 'conveyancer'],
        reason: 'Category is {value}',
        withdraws_queued_draft: true,
      },
      {
        name: 'Melbourne',
        field: 'pcode',
        operator: 'in ranges',
        value: ['3000-3207', '3800-3810'],
        reason: 'Postcode {value} is outside Melbourne',
        withdraws_queued_draft: true,
      },
      {
        name: 'Has an email',
        field: 'email',
        operator: 'is not empty',
        value: null,
        reason: 'No email',
        withdraws_queued_draft: false,
      },
    ],
    judgement_rules: ['Skip an agency that sells only commercial property.'],
    first_email_leaves_out: ['Turnaround'],
    handoff_topics: ['rates', 'exclusivity'],
    stop_keywords: ['no thanks'],
    promise_wording: ['lowest rate'],
  },
  guarantees: ['A Stop is permanent.', 'No Fact sheet means no Drafts.'],
  fact_sheet: {
    as_at: '2026-12-22',
    facts: [
      { name: 'Who we are', detail: 'Tidewater Home Loans, a mortgage broker.', changed_on: null, was: null },
      {
        name: 'Turnaround',
        detail: 'We reply within 3 business days.',
        changed_on: '2026-12-22',
        was: 'We reply within 1 business day.',
      },
    ],
  },
  never_contact: [
    { domain: 'rivalhomes.example', source: 'do-not-contact list', since: '2026-10-14' },
    {
      domain: 'bayside.example',
      source: 'stop',
      since: '2026-12-22',
      business: 'Bayside Realty',
      thread: 'T-02',
      reply: 'T-02 2026-12-21T15:45+10:00',
    },
  ],
  problems: [],
}

const files: Schemas['DataFiles'] = {
  fact_sheet: { text: 'fact,detail\nWho we are,Tidewater Home Loans, a mortgage broker.\n', rows: 1 },
  do_not_contact_list: { text: 'email_domain,added\nrivalhomes.example,2026-10-14\n', rows: 1 },
  inbox_days: [],
  new_date: null,
}

function answer(body: Schemas['Setup'] | (() => Response), writes: Record<string, (request: Request) => Promise<Response>> = {}) {
  return stubApi({
    ...writes,
    'GET /api/clients': clientList('tidewater'),
    'GET /api/formats': formats(),
    [`GET ${CLIENT}`]: json(200, { name: 'Tidewater Home Loans', tagline: 'ACL 100200' }),
    [`GET ${CLIENT}/threads`]: json(200, []),
    [`GET ${CLIENT}/outbox`]: json(200, []),
    [`GET ${CLIENT}/runs`]: json(200, { runs: [], outside_runs: [] }),
    [`GET ${CLIENT}/simulation`]: json(200, { dates: [], next_date: null, running: null }),
    [`GET ${CLIENT}/setup`]: typeof body === 'function' ? body : json(200, body),
    [`GET ${CLIENT}/setup/files`]: json(200, files),
  })
}

test('Setup shows what the pipeline works from, with Edit on every part but the Guarantees', async () => {
  answer(setup)

  renderApp('/clients/tidewater/setup')

  expect(await screen.findByRole('heading', { level: 1, name: 'Setup' })).toBeInTheDocument()
  const nav = screen.getByRole('navigation', { name: 'Main' })
  expect(within(nav).getByRole('link', { name: 'Setup' })).toHaveAttribute('aria-current', 'page')
  expect(screen.getByText('Rules and identity files are valid')).toBeInTheDocument()

  const rules = screen.getByRole('region', { name: 'Rules' })
  const fieldRules = within(within(rules).getByRole('table', { name: 'Field rules' }))
    .getAllByRole('row')
    .slice(1)
  expect(fieldRules.map((row) => row.textContent)).toEqual([
    '1Agents onlycategoryis one ofreal estate agent, conveyancerYes',
    '2Melbournepcodein ranges3000 to 3207, 3800 to 3810Yes',
    '3Has an emailemailis not emptyNo',
  ])
  expect(within(rules).getByText('pcode', { selector: 'dt' })).toBeInTheDocument()
  expect(within(rules).getByText('Turnaround')).toBeInTheDocument()
  expect(within(rules).getByRole('columnheader', { name: 'Withdraws a waiting Draft' })).toBeInTheDocument()
  expect(within(rules).getByText('Skip an agency that sells only commercial property.')).toBeInTheDocument()
  expect(within(rules).getByText('Fixed in code for every Client')).toBeInTheDocument()
  expect(within(rules).getByText('A Stop is permanent.')).toBeInTheDocument()

  const facts = screen.getByRole('region', { name: 'Fact sheet' })
  expect(within(facts).getByText('In force for the run of 22 Dec 2026')).toBeInTheDocument()
  const turnaround = within(facts).getByRole('row', { name: /Turnaround/ })
  expect(turnaround).toHaveTextContent('We reply within 3 business days.')
  expect(turnaround).toHaveTextContent('22 Dec 2026')
  expect(turnaround).toHaveTextContent('Was: We reply within 1 business day.')

  const never = screen.getByRole('region', { name: 'Never contact' })
  expect(within(never).getByRole('row', { name: /rivalhomes\.example/ })).toHaveTextContent(
    'rivalhomes.exampleDo-not-contact list14 Oct 2026',
  )
  expect(within(never).getByRole('row', { name: /bayside\.example/ })).toHaveTextContent(
    'bayside.exampleStop, from a reply22 Dec 2026',
  )

  const skill = screen.getByRole('region', { name: 'Skill' })
  expect(within(skill).getByText('tidewater-referrals')).toBeInTheDocument()
  expect(within(skill).getByText('The Writer, on every Draft')).toBeInTheDocument()
  expect(within(skill).getByText(/Keep it short\. Never quote a rate\./)).toBeInTheDocument()
  const whole = within(skill).getByRole('button', { name: 'Show the whole file' })
  await userEvent.click(whole)
  expect(whole).toHaveAttribute('aria-expanded', 'true')

  const identity = screen.getByRole('region', { name: 'Identity' })
  expect(within(identity).getByText('The Tidewater desk')).toBeInTheDocument()
  expect(within(identity).getByText('A note from Tidewater Home Loans')).toBeInTheDocument()
  expect(within(identity).getByText('Reply no thanks and we will not write again.')).toBeInTheDocument()

  const words = screen.getByRole('region', { name: 'Words and topics' })
  expect(within(words).getByText('Rates')).toBeInTheDocument()
  expect(within(words).getByText('Exclusivity')).toBeInTheDocument()
  expect(within(words).getByText('no thanks')).toBeInTheDocument()
  expect(within(words).getByText('lowest rate')).toBeInTheDocument()

  // Nothing can be typed until an Edit opens its section's form. (The top bar's simulation
  // control is on every screen.)
  const page = screen.getByRole('main')
  const simulation = within(page).getByRole('region', { name: 'Simulation' })
  expect(
    within(page)
      .getAllByRole('button')
      .filter((button) => !simulation.contains(button))
      .map((button) => button.textContent),
  ).toEqual(['Edit', 'Edit', 'Edit', 'Paste days', 'Add a date', 'Edit', 'Show less', 'Edit', 'Edit'])
  expect(within(page).queryByRole('textbox')).not.toBeInTheDocument()
  // The inbox days table's header holds a label only a screen reader reads.
  expectEveryScrollingPartToHoldItsContent()
})

test('A file a run would stop on shows the message the run stops with', async () => {
  answer({
    ...setup,
    rules: null,
    fact_sheet: null,
    problems: [
      { part: 'rules', path: '/clients/tidewater/rules.toml', cause: "field rule 'Melbourne': unknown operator 'near'" },
      { part: 'fact sheet', path: '/clients/tidewater/fact-sheet.csv', cause: 'file is missing' },
    ],
  })

  renderApp('/clients/tidewater/setup')

  expect(await screen.findByText('The rules file is not valid')).toBeInTheDocument()
  const alerts = screen.getAllByRole('alert')
  expect(alerts[0]).toHaveTextContent("field rule 'Melbourne': unknown operator 'near'")
  // The file is named from inside the Client's folder, as a refused save names it.
  expect(within(alerts[0]!).getByText('rules.toml')).toBeInTheDocument()
  expect(alerts[1]).toHaveTextContent('file is missing')

  const facts = screen.getByRole('region', { name: 'Fact sheet' })
  expect(within(facts).getByText('The Fact sheet cannot be used: file is missing.')).toBeInTheDocument()
  const rules = screen.getByRole('region', { name: 'Rules' })
  expect(within(rules).getByText('A Stop is permanent.')).toBeInTheDocument()
})

test('A rules file a run would stop on is edited as text until a run would read it, then its form returns', async () => {
  const user = userEvent.setup()
  const broken = 'id = "ref\n'
  const cause = 'Invalid TOML: illegal character at line 1'
  let fixed = false
  const sent: unknown[] = []
  answer(
    () =>
      json(
        200,
        fixed
          ? setup
          : {
              ...setup,
              rules: null,
              problems: [{ part: 'rules', path: '/clients/tidewater/rules.toml', cause, text: broken }],
            },
      ),
    {
      [`POST ${CLIENT}/setup/text`]: async (request) => {
        const body = (await request.json()) as { part: string; text: string }
        sent.push(body)
        if (body.text === broken) {
          return json(422, { detail: `rules.toml: ${cause}`, path: 'rules.toml', cause })
        }
        fixed = true
        return new Response(null, { status: 204 })
      },
    },
  )
  renderApp('/clients/tidewater/setup')

  const rules = await screen.findByRole('region', { name: 'Rules' })
  expect(within(rules).queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument()
  await user.click(within(rules).getByRole('button', { name: 'Edit as text' }))
  const box = within(rules).getByRole('textbox', { name: 'rules.toml' })
  expect(box).toHaveValue(broken)

  await user.click(within(rules).getByRole('button', { name: 'Save' }))
  expect(await within(rules).findByRole('alert')).toHaveTextContent(`rules.toml: ${cause}`)

  await user.clear(box)
  await user.type(box, 'id = "ref"')
  await user.click(within(rules).getByRole('button', { name: 'Save' }))

  expect(await within(rules).findByRole('button', { name: 'Edit' })).toBeInTheDocument()
  expect(within(rules).queryByRole('textbox')).not.toBeInTheDocument()
  expect(sent).toEqual([
    { part: 'rules', text: broken },
    { part: 'rules', text: 'id = "ref"' },
  ])
})
