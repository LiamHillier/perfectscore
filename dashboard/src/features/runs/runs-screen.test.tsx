import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { clientList, expectEveryScrollingPartToHoldItsContent, json, renderApp, stubApi } from '@/test/harness'

const CLIENT = '/api/clients/perfect-score'

const usage = (decider: number, writer: number): Schemas['RoleUsage'][] => [
  { role: 'decider', model: 'claude-haiku-5-5', calls: decider, input_tokens: 1000 * decider, output_tokens: 100 * decider, cost_usd: 0.001 * decider },
  { role: 'writer', model: 'claude-sonnet-5-5', calls: writer, input_tokens: 2000 * writer, output_tokens: 400 * writer, cost_usd: 0.03 * writer },
]

const runs: Schemas['RunLog'] = {
  runs: [
    { run_id: 1, run_date: '2026-12-21', status: 'completed', prospects_read: 14, replies_read: 0, outcomes: { draft: 6, skip: 8 }, usage: usage(6, 6) },
    {
      run_id: 2,
      run_date: '2026-12-22',
      status: 'completed with deferred items',
      prospects_read: 2,
      replies_read: 5,
      outcomes: { draft: 2, 'draft and hand off': 1, 'hand off': 1, stop: 1, skip: 1, deferred: 1, 'fact changed': 1 },
      usage: usage(5, 3),
    },
    {
      run_id: 3,
      run_date: '2026-12-22',
      status: 'stopped',
      alert: {
        path: '/clients/perfect-score/fact-sheet.csv',
        cause: 'file is missing',
        file: '/clients/perfect-score/alerts/2026-12-22-run-3.txt',
      },
      prospects_read: 0,
      replies_read: 0,
      outcomes: {},
      usage: [],
    },
  ],
  outside_runs: [
    { role: 'writer', model: 'claude-sonnet-5-5', calls: 1, input_tokens: 1000, output_tokens: 300, cost_usd: 0.025 },
    { role: 'reviewer', model: 'claude-sonnet-5-5', calls: 1, input_tokens: 400, output_tokens: 100, cost_usd: 0.015 },
  ],
}

const decision = (
  item_kind: Schemas['ItemKind'],
  item_id: string,
  subject: string,
  outcome: Schemas['Outcome'],
  rule: string,
  reason: string,
  role: Schemas['Role'] | null = null,
): Schemas['Decision'] => ({ item_kind, item_id, subject, outcome, rule, reason, failures: [], role })

const nerang: Schemas['ProspectField'][] = [{ name: 'id', value: 'B-15' }, { name: 'business', value: 'Nerang Motors' }, { name: 'type', value: 'car dealer' }, { name: 'suburb', value: 'Nerang' }, { name: 'postcode', value: '4211' }]

const day2: Schemas['RunDecision'][] = [
  { decision: decision('prospect', 'B-15', 'Nerang Motors', 'deferred', 'Model error', "The Writer's call failed: overloaded", 'writer'), thread: null, fields: nerang },
  { decision: decision('prospect', 'B-16', 'Gold Coast Prestige Cars', 'skip', 'One contact per Business', 'Same Business as B-01'), thread: 'B-01', fields: [{ name: 'id', value: 'B-16' }] },
  {
    decision: decision('reply', 'B-01 2026-12-21T13:20+10:00', 'Gold Coast Prestige Cars', 'draft and hand off', 'Hand-off topics', 'Two questions covered; referral fees handed off'),
    thread: 'B-01',
    received_at: '2026-12-21T13:20:00+10:00',
    fields: [],
  },
  { decision: decision('reply', 'B-02 2026-12-21T15:45+10:00', 'Northside Finance Brokers', 'stop', 'Stop keyword', 'Matched the Stop keyword "remove me"'), thread: 'B-02', fields: [] },
  { decision: decision('reply', 'B-14 2026-12-22T11:00+10:00', 'GC Business Accountants', 'hand off', 'Hand-off topics', 'Call-backs are a Hand-off topic'), thread: 'B-14', fields: [] },
  { decision: decision('reply', 'B-03 2026-12-22T08:10+10:00', 'Coastal Home Loans', 'draft', 'All rules passed', 'Covered by the Fact sheet'), thread: 'B-03', fields: [] },
  { decision: decision('reply', 'B-09 2026-12-22T09:30+10:00', 'Banora Accounting', 'draft', 'All rules passed', 'Covered by the Fact sheet'), thread: 'B-09', fields: [] },
  { decision: decision('fact change', '2026-12-22 Booking time', 'Booking time', 'fact changed', 'Fact change', 'Booking time is now 5 business days'), thread: null, fields: [] },
]

test('Runs lists every run, opens the latest, and shows what a picked run decided and cost', async () => {
  const requests = stubApi({
    'GET /api/clients': clientList('perfect-score'),
    [`GET ${CLIENT}`]: json(200, { name: 'Perfect Score', tagline: 'ACL 562270' }),
    [`GET ${CLIENT}/threads`]: json(200, []),
    [`GET ${CLIENT}/outbox`]: json(200, []),
    [`GET ${CLIENT}/runs`]: json(200, runs),
    [`GET ${CLIENT}/simulation`]: json(200, { dates: [], next_date: null, running: null }),
    [`GET ${CLIENT}/runs/2/decisions`]: json(200, day2),
  })

  const { router } = renderApp('/clients/perfect-score/runs')

  expect(await screen.findByRole('heading', { level: 1, name: 'Runs' })).toBeInTheDocument()
  // The top bar names the latest run on every screen.
  expect(screen.getByText('Run of 22 Dec 2026 stopped')).toBeInTheDocument()
  expect(within(screen.getByRole('navigation', { name: 'Main' })).getByRole('link', { name: 'Runs' })).toBeInTheDocument()

  // The latest run is picked on arrival: it stopped, so it shows its alert and no decisions.
  expect(screen.getByRole('heading', { level: 2, name: 'Run 2 of 22 Dec 2026' })).toBeInTheDocument()
  const alert = screen.getByRole('alert')
  expect(alert).toHaveTextContent('The latest run stopped: file is missing (fact-sheet.csv)')
  expect(alert).toHaveTextContent('alerts/2026-12-22-run-3.txt')
  expect(screen.getByText('No decisions. No model was called, so there are no tokens and no cost.')).toBeInTheDocument()

  const table = screen.getByRole('table', { name: 'All runs' })
  const [, stopped, deferred, first] = within(table).getAllByRole('row')
  expect(stopped).toHaveTextContent('Run 2 of this date')
  expect(stopped).toHaveTextContent('Showing below')
  expect(stopped).toHaveTextContent('Stopped')
  expect(deferred).toHaveTextContent('2 Prospects, 5 replies')
  expect(deferred).toHaveTextContent('Completed, 1 deferred')
  expect(first).toHaveTextContent('14 Prospects, 0 replies')
  expect(first).toHaveTextContent('Completed')
  expect(screen.getByText('Drafting from Guidance outside the runs: 2 calls, 1,800 tokens, $0.040')).toBeInTheDocument()

  await userEvent.click(within(deferred!).getByRole('button', { name: /22 Dec 2026/ }))

  expect(router.state.location.search).toEqual({ run: 2 })
  expect(screen.getByRole('heading', { level: 2, name: 'Run of 22 Dec 2026' })).toBeInTheDocument()
  expect(await screen.findByRole('alert')).toHaveTextContent('The run of 22 Dec 2026 finished with 1 item deferred')
  expect(screen.getByRole('alert')).toHaveTextContent('B-15 · Writer · model error')

  const decisions = await screen.findByRole('table', { name: 'Decisions' })
  expect(within(decisions).getAllByRole('row')).toHaveLength(9)
  const b03 = within(decisions).getByRole('link', { name: 'Coastal Home Loans' })
  expect(b03).toHaveAttribute('href', '/clients/perfect-score/threads?filter=all&thread=B-03')
  // A reply's row shows the Thread it is on, as the row carries it.
  expect(within(b03.closest('tr')!).getAllByRole('cell')[0]).toHaveTextContent(/^B-03$/)
  const nerangRow = within(decisions).getByText('Nerang Motors').closest('tr')!
  expect(within(nerangRow).queryByRole('link')).not.toBeInTheDocument()
  expect(nerangRow).toHaveTextContent('Car dealer · Nerang · 4211')
  expect(nerangRow).toHaveTextContent('Deferred')
  expect(within(decisions).getByText('Booking time').closest('tr')).toHaveTextContent('Fact sheet change')
  expect(screen.getByText(/Showing 8 of 8 decisions/)).toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'Hand-offs, 2' }))
  expect(within(decisions).getAllByRole('row')).toHaveLength(3)
  expect(screen.getByText(/Showing 2 of 8 decisions/)).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Hand-offs, 2', pressed: true }))
  expect(within(decisions).getAllByRole('row')).toHaveLength(9)

  const cost = screen.getByRole('table', { name: 'Cost by role' })
  expect(cost).toHaveTextContent('claude-haiku-5-5')
  expect(within(cost).getByText('Writer').closest('tr')).toHaveTextContent('6,000')
  expect(requests.map((request) => new URL(request.url).pathname)).not.toContain(`${CLIENT}/runs/3/decisions`)
  expectEveryScrollingPartToHoldItsContent()
})
