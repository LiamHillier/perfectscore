import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { clientList, formats, json, renderApp, stubApi } from '@/test/harness'

const CLIENT = '/api/clients/tidewater'

const rules: Schemas['SetupRules'] = {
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
      reason: 'Category is {value}, not an agent or conveyancer',
      withdraws_queued_draft: true,
    },
    {
      name: 'Melbourne',
      field: 'pcode',
      operator: 'in ranges',
      value: ['3000-3207'],
      reason: 'Postcode {value} is outside Melbourne',
      withdraws_queued_draft: true,
    },
  ],
  judgement_rules: ['Skip an agency that sells only commercial property.'],
  first_email_leaves_out: [],
  handoff_topics: ['rates', 'exclusivity'],
  stop_keywords: ['no thanks'],
  promise_wording: ['lowest rate'],
}

const setup: Schemas['Setup'] = {
  identity: {
    name: 'Tidewater Home Loans',
    sender_name: 'Tidewater Home Loans',
    sign_off: 'Tidewater lending desk',
    unsubscribe_line: 'Reply no thanks and we will not write again.',
    first_email_subject: 'A note from Tidewater Home Loans',
    tagline: null,
  },
  skill: {
    name: 'tidewater-referrals',
    description: 'How Tidewater Home Loans writes to agents who could refer buyers.',
    body: '# Writing for Tidewater\n\nKeep it short. Never quote a rate.',
  },
  rules,
  guarantees: ['A Stop is permanent.'],
  fact_sheet: {
    as_at: null,
    facts: [
      { name: 'Who we are', detail: 'Tidewater Home Loans, a mortgage broker.', changed_on: null, was: null },
      { name: 'Response time', detail: 'We call a referred buyer within a day.', changed_on: null, was: null },
    ],
  },
  never_contact: [],
  problems: [],
}

const files: Schemas['DataFiles'] = {
  fact_sheet: { text: 'fact,detail\nWho we are,Tidewater Home Loans.\n', rows: 1 },
  do_not_contact_list: { text: 'email_domain\n', rows: 0 },
  inbox_days: [],
  new_date: null,
}

/** The API for Setup, with `writes` answering the saves. Returns the requests made. */
function answer(writes: Record<string, (request: Request) => Response | Promise<Response>> = {}) {
  return stubApi({
    'GET /api/clients': clientList('tidewater'),
    'GET /api/formats': formats(),
    [`GET ${CLIENT}`]: json(200, { name: 'Tidewater Home Loans', tagline: null }),
    [`GET ${CLIENT}/threads`]: json(200, []),
    [`GET ${CLIENT}/outbox`]: json(200, []),
    [`GET ${CLIENT}/runs`]: json(200, { runs: [], outside_runs: [] }),
    [`GET ${CLIENT}/simulation`]: json(200, { dates: [], next_date: null, running: null }),
    [`GET ${CLIENT}/setup`]: json(200, setup),
    [`GET ${CLIENT}/setup/files`]: json(200, files),
    ...writes,
  })
}

/** Answers a save with what it was sent, and keeps each body sent, in order. */
function saves() {
  const bodies: unknown[] = []
  const answer = async (request: Request) => {
    const body: unknown = await request.json()
    bodies.push(body)
    return new Response(null, { status: 204 })
  }
  return { bodies, answer }
}

test('A Field rule is moved up and changed in place, and the whole rules file is saved', async () => {
  const user = userEvent.setup()
  const saved = saves()
  answer({ [`POST ${CLIENT}/setup/rules`]: saved.answer })
  renderApp('/clients/tidewater/setup')

  const section = await screen.findByRole('region', { name: 'Rules' })
  await user.click(within(section).getByRole('button', { name: 'Edit' }))
  await user.click(within(section).getByRole('button', { name: 'Move rule 2 up' }))
  const first = within(section).getByRole('group', { name: 'Field rule 1' })
  expect(within(first).getByLabelText('Name')).toHaveValue('Melbourne')
  const reason = within(first).getByLabelText('Reason')
  await user.clear(reason)
  await user.type(reason, 'Postcode {{value} is not in Melbourne')
  await user.click(within(first).getByRole('button', { name: 'Add a value' }))
  await user.type(within(first).getByLabelText('Value 2'), '3800-3810')
  await user.click(within(section).getByRole('button', { name: 'Save' }))

  expect(await within(section).findByRole('button', { name: 'Edit' })).toBeInTheDocument()
  expect(saved.bodies).toEqual([{
    ...rules,
    field_rules: [
      {
        ...rules.field_rules[1],
        value: ['3000-3207', '3800-3810'],
        reason: 'Postcode {value} is not in Melbourne',
      },
      rules.field_rules[0],
    ],
  }])
})

test('A refused save shows the reason beside the buttons and keeps what was typed', async () => {
  const user = userEvent.setup()
  const reason = "field rule 'Melbourne': 'equals' needs a single value"
  answer({
    [`POST ${CLIENT}/setup/rules`]: () =>
      json(422, {
        detail: `/srv/clients/tidewater/rules.toml: ${reason}`,
        path: 'clients/tidewater/rules.toml',
        cause: reason,
      }),
  })
  renderApp('/clients/tidewater/setup')

  const section = await screen.findByRole('region', { name: 'Rules' })
  await user.click(within(section).getByRole('button', { name: 'Edit' }))
  const melbourne = within(section).getByRole('group', { name: 'Field rule 2' })
  await user.clear(within(melbourne).getByLabelText('Name'))
  await user.type(within(melbourne).getByLabelText('Name'), 'Inner Melbourne')
  await user.click(within(section).getByRole('button', { name: 'Save' }))

  const refusal = await within(section).findByRole('alert')
  expect(refusal).toHaveTextContent('Not saved · the file is unchanged')
  expect(refusal).toHaveTextContent(`clients/tidewater/rules.toml: ${reason}`)
  expect(refusal).not.toHaveTextContent('/srv/clients')
  expect(within(melbourne).getByLabelText('Name')).toHaveValue('Inner Melbourne')
  expect(within(section).getByRole('button', { name: 'Save' })).toBeEnabled()

  await user.click(within(section).getByRole('button', { name: 'Cancel' }))
  expect(within(section).queryByRole('alert')).not.toBeInTheDocument()
  expect(within(section).getByRole('table', { name: 'Field rules' })).toHaveTextContent('Melbourne')
})

test('The identity and the Skill are edited in place and saved', async () => {
  const user = userEvent.setup()
  const identitySaves = saves()
  const skillSaves = saves()
  answer({
    [`POST ${CLIENT}/setup/identity`]: identitySaves.answer,
    [`POST ${CLIENT}/setup/skill`]: skillSaves.answer,
  })
  renderApp('/clients/tidewater/setup')

  const identity = await screen.findByRole('region', { name: 'Identity' })
  await user.click(within(identity).getByRole('button', { name: 'Edit' }))
  await user.type(within(identity).getByLabelText('Under the name'), 'Melbourne')
  await user.clear(within(identity).getByLabelText('Sign-off'))
  await user.type(within(identity).getByLabelText('Sign-off'), 'Regards,{Enter}Tidewater lending desk')
  await user.click(within(identity).getByRole('button', { name: 'Save' }))

  const skill = screen.getByRole('region', { name: 'Skill' })
  await user.click(within(skill).getByRole('button', { name: 'Edit' }))
  await user.type(within(skill).getByLabelText('Body'), '{Enter}{Enter}Never name a lender.')
  await user.click(within(skill).getByRole('button', { name: 'Save' }))

  expect(await within(skill).findByRole('button', { name: 'Edit' })).toBeInTheDocument()
  expect(identitySaves.bodies).toEqual([
    { ...setup.identity, tagline: 'Melbourne', sign_off: 'Regards,\nTidewater lending desk' },
  ])
  expect(skillSaves.bodies).toEqual([
    { ...setup.skill, body: `${setup.skill!.body}\n\nNever name a lender.` },
  ])
})

test('Hand-off topics, Stop keywords and promise wording are saved with the rest of the rules file', async () => {
  const user = userEvent.setup()
  const saved = saves()
  answer({ [`POST ${CLIENT}/setup/rules`]: saved.answer })
  renderApp('/clients/tidewater/setup')

  const words = await screen.findByRole('region', { name: 'Words and topics' })
  await user.click(within(words).getByRole('button', { name: 'Edit' }))
  await user.click(within(words).getByRole('button', { name: 'Add a Hand-off topic' }))
  await user.type(within(words).getByLabelText('Hand-off topic 3'), 'fees')
  await user.click(within(words).getByRole('button', { name: 'Remove Stop keyword 1' }))
  await user.click(within(words).getByRole('button', { name: 'Save' }))

  expect(await within(words).findByRole('button', { name: 'Edit' })).toBeInTheDocument()
  expect(saved.bodies).toEqual([
    { ...rules, handoff_topics: ['rates', 'exclusivity', 'fees'], stop_keywords: [] },
  ])
})
