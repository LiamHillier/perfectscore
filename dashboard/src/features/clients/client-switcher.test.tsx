import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { clientList, formats, json, renderApp, stubApi } from '@/test/harness'

function setupOf(name: string, sender: string): Schemas['Setup'] {
  return {
    identity: {
      name,
      sender_name: sender,
      sign_off: `Regards,\n${sender}`,
      unsubscribe_line: 'Reply stop and we will not write again.',
      first_email_subject: `A note from ${name}`,
      tagline: null,
    },
    skill: { name: 'writing', description: 'How to write.', body: 'Keep it short.' },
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
}

/** The API for two Clients, each answering with its own name and Setup. */
function twoClients() {
  const table: Parameters<typeof stubApi>[0] = {
    'GET /api/clients': clientList(
      { client: 'tidewater', name: 'Tidewater Home Loans' },
      { client: 'harbour-dental', name: 'Harbour Dental', tagline: 'Est. 1998' },
    ),
    'GET /api/formats': formats(),
  }
  for (const [client, name, sender] of [
    ['tidewater', 'Tidewater Home Loans', 'The Tidewater desk'],
    ['harbour-dental', 'Harbour Dental', 'The Harbour front desk'],
  ] as const) {
    const at = `/api/clients/${client}`
    table[`GET ${at}`] = json(200, { name, tagline: null })
    table[`GET ${at}/threads`] = json(200, [])
    table[`GET ${at}/outbox`] = json(200, [])
    table[`GET ${at}/runs`] = json(200, { runs: [], outside_runs: [] })
    table[`GET ${at}/simulation`] = json(200, { dates: [], next_date: null, running: null })
    table[`GET ${at}/setup`] = json(200, setupOf(name, sender))
    table[`GET ${at}/setup/files`] = json(200, {
      fact_sheet: null,
      do_not_contact_list: null,
      inbox_days: [],
      new_date: null,
    })
  }
  return stubApi(table)
}

test('The sidebar lists every Client, and picking another opens the same screen for it', async () => {
  twoClients()

  const { router } = renderApp('/clients/tidewater/setup')

  const identity = await screen.findByRole('region', { name: 'Identity' })
  expect(within(identity).getByText('The Tidewater desk')).toBeInTheDocument()
  const nav = screen.getByRole('navigation', { name: 'Main' })
  const clients = within(nav).getByRole('group', { name: 'Clients' })
  const tidewater = within(clients).getByRole('link', { name: /Tidewater Home Loans/ })
  const harbour = within(clients).getByRole('link', { name: /Harbour Dental/ })
  expect(tidewater).toHaveAttribute('aria-current', 'page')
  expect(harbour).toHaveTextContent('Est. 1998')
  expect(harbour).not.toHaveAttribute('aria-current')

  await userEvent.click(harbour)

  await waitFor(() => expect(router.state.location.pathname).toBe('/clients/harbour-dental/setup'))
  const switched = await screen.findByRole('region', { name: 'Identity' })
  expect(await within(switched).findByText('The Harbour front desk')).toBeInTheDocument()
  expect(within(switched).queryByText('The Tidewater desk')).not.toBeInTheDocument()
  expect(within(clients).getByRole('link', { name: /Harbour Dental/ })).toHaveAttribute('aria-current', 'page')
  expect(within(clients).getByRole('link', { name: /Tidewater Home Loans/ })).not.toHaveAttribute('aria-current')
  expect(within(nav).getByRole('link', { name: 'Setup' })).toHaveAttribute('aria-current', 'page')
  expect(within(nav).getByRole('link', { name: /Threads/ })).toHaveAttribute('href', '/clients/harbour-dental/threads')
  // The top bar names the Client and screen shown.
  await waitFor(() => expect(screen.getByRole('main')).toHaveTextContent('Harbour Dental/Setup'))
})

test('New Client is in the sidebar and opens its own screen', async () => {
  twoClients()

  const { router } = renderApp('/clients/tidewater/threads')

  const nav = await screen.findByRole('navigation', { name: 'Main' })
  await userEvent.click(await within(nav).findByRole('link', { name: 'New Client' }))

  await waitFor(() => expect(router.state.location.pathname).toBe('/new-client'))
  expect(await screen.findByRole('heading', { level: 1, name: 'New Client' })).toBeInTheDocument()
  expect(within(nav).getByRole('link', { name: /Tidewater Home Loans/ })).not.toHaveAttribute('aria-current')
})

test('A link to a Client the clients folder does not hold says why, and the sidebar stays', async () => {
  const missing = json(404, { detail: 'there is no Client nobody in the clients folder' })
  stubApi({
    'GET /api/clients': clientList({ client: 'tidewater', name: 'Tidewater Home Loans' }),
    'GET /api/clients/nobody': missing,
    'GET /api/clients/nobody/threads': missing,
    'GET /api/clients/nobody/outbox': missing,
    'GET /api/clients/nobody/runs': missing,
    'GET /api/clients/nobody/simulation': missing,
  })

  renderApp('/clients/nobody/threads')

  expect(await screen.findByRole('alert')).toHaveTextContent('there is no Client nobody in the clients folder')
  const nav = screen.getByRole('navigation', { name: 'Main' })
  expect(within(nav).getByRole('link', { name: /Tidewater Home Loans/ })).toBeInTheDocument()
})
