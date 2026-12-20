import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'

import type { Schemas } from '@/lib/api/client'
import { clientList, json, renderApp, stubApi } from '@/test/harness'

const CLIENT = '/api/clients/perfect-score'

const noRuns: Schemas['RunLog'] = { runs: [], outside_runs: [] }

const day1Run: Schemas['Run'] = {
  run_id: 1,
  run_date: '2026-12-21',
  status: 'completed',
  prospects_read: 14,
  replies_read: 0,
  outcomes: { draft: 6, skip: 8 },
  usage: [],
}

const day1: Schemas['RunResult'] = {
  run_id: 1,
  client_name: 'Perfect Score',
  run_date: '2026-12-21',
  status: 'completed',
  decisions: [],
  alert: null,
  usage: [],
}

const alert: Schemas['Alert'] = {
  path: '/clients/perfect-score/fact-sheet.csv',
  cause: 'file is missing',
  file: '/clients/perfect-score/alerts/2026-12-22-run-3.txt',
}

const run3: Schemas['RunResult'] = {
  run_id: 3,
  client_name: 'perfect-score',
  run_date: '2026-12-22',
  status: 'stopped',
  decisions: [],
  alert,
  usage: [],
}

const simulation = (next_date: string | null, running: string | null = null): Schemas['Simulation'] => ({
  dates: ['2026-12-21', '2026-12-22'],
  next_date,
  running,
})

const base = {
  'GET /api/clients': clientList('perfect-score'),
  [`GET ${CLIENT}`]: json(200, { name: 'Perfect Score', tagline: 'ACL 562270' }),
  [`GET ${CLIENT}/threads`]: json(200, []),
  [`GET ${CLIENT}/outbox`]: json(200, []),
}

/** The top bar, where the control sits on every screen. */
function topBar(): HTMLElement {
  return screen.getByRole('region', { name: 'Simulation' })
}

function paths(requests: Request[], method: string): string[] {
  return requests.filter((request) => request.method === method).map((request) => new URL(request.url).pathname)
}

test('Run <date> runs the next inbox date, says which date is running, then opens the Runs screen on that run', async () => {
  let finish: (response: Response) => void = () => {}
  let ran = false
  const requests = stubApi({
    ...base,
    [`GET ${CLIENT}/runs`]: () => json(200, ran ? { runs: [day1Run], outside_runs: [] } : noRuns),
    [`GET ${CLIENT}/simulation`]: () => json(200, simulation(ran ? '2026-12-22' : '2026-12-21')),
    [`POST ${CLIENT}/simulation/run-next`]: () =>
      new Promise<Response>((resolve) => {
        finish = resolve
      }),
  })

  const { router } = renderApp('/clients/perfect-score/threads')

  const run = await within(await screen.findByRole('region', { name: 'Simulation' })).findByRole('button', {
    name: 'Run 21 Dec 2026',
  })
  await userEvent.click(run)

  // While it runs, the control names the date and the other actions wait.
  const running = within(topBar()).getByRole('button', { name: 'Running 21 Dec 2026…' })
  expect(running).toBeDisabled()
  expect(within(topBar()).getByRole('button', { name: 'Start over' })).toBeDisabled()
  expect(paths(requests, 'POST')).toEqual([`${CLIENT}/simulation/run-next`])

  const before = requests.length
  ran = true
  finish(json(200, day1))

  // When it ends, the Runs screen opens on that run, and every screen's data is read again.
  await waitFor(() => expect(router.state.location.pathname).toBe('/clients/perfect-score/runs'))
  expect(router.state.location.search).toEqual({ run: 1 })
  expect(await screen.findByRole('heading', { level: 2, name: 'Run of 21 Dec 2026' })).toBeInTheDocument()
  const after = paths(requests.slice(before), 'GET')
  expect(after).toEqual(expect.arrayContaining([`${CLIENT}/threads`, `${CLIENT}/outbox`, `${CLIENT}/runs`, `${CLIENT}/simulation`]))
  expect(await within(topBar()).findByRole('button', { name: 'Run 22 Dec 2026' })).toBeEnabled()
  expect(within(topBar()).queryByRole('alert')).not.toBeInTheDocument()
})

test('Once every date has been run, it runs the last again without the Fact sheet and says why that run stopped', async () => {
  let ran = false
  const requests = stubApi({
    ...base,
    [`GET ${CLIENT}/runs`]: () => json(200, ran ? { runs: [{ ...day1Run, run_id: 3, run_date: '2026-12-22', status: 'stopped', alert }], outside_runs: [] } : noRuns),
    [`GET ${CLIENT}/simulation`]: json(200, simulation(null)),
    [`POST ${CLIENT}/simulation/run-again-without-fact-sheet`]: () => {
      ran = true
      return json(200, run3)
    },
  })

  const { router } = renderApp('/clients/perfect-score/threads')

  await userEvent.click(
    await within(await screen.findByRole('region', { name: 'Simulation' })).findByRole('button', {
      name: 'Run 22 Dec 2026 again without the Fact sheet',
    }),
  )

  await waitFor(() => expect(router.state.location.search).toEqual({ run: 3 }))
  expect(within(topBar()).getByRole('alert')).toHaveTextContent('Run of 22 Dec 2026 stopped: file is missing (fact-sheet.csv)')
  expect(paths(requests, 'POST')).toEqual([`${CLIENT}/simulation/run-again-without-fact-sheet`])
})

test('Start over asks first: Esc sends nothing, and confirming clears the walk-through', async () => {
  let cleared = false
  const requests = stubApi({
    ...base,
    [`GET ${CLIENT}/runs`]: () => json(200, cleared ? noRuns : { runs: [day1Run], outside_runs: [] }),
    [`GET ${CLIENT}/simulation`]: () => json(200, simulation(cleared ? '2026-12-21' : '2026-12-22')),
    [`POST ${CLIENT}/simulation/start-over`]: () => {
      cleared = true
      return new Response(null, { status: 204 })
    },
  })

  const { router } = renderApp('/clients/perfect-score/runs?run=1')

  const startOver = await within(await screen.findByRole('region', { name: 'Simulation' })).findByRole('button', {
    name: 'Start over',
  })
  await userEvent.click(startOver)
  const dialog = await screen.findByRole('alertdialog', { name: 'Start the walk-through over?' })
  expect(dialog).toHaveTextContent(
    'Perfect Score’s memory, its Outbox file, its alerts and its run reports are cleared',
  )
  expect(dialog).toHaveTextContent('Its rules, Skill, Fact sheet, do-not-contact list and inboxes are not changed.')
  await userEvent.keyboard('{Escape}')
  expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
  expect(paths(requests, 'POST')).toEqual([])

  await userEvent.click(startOver)
  await screen.findByRole('alertdialog', { name: 'Start the walk-through over?' })
  await userEvent.keyboard('{Enter}')

  await waitFor(() => expect(paths(requests, 'POST')).toEqual([`${CLIENT}/simulation/start-over`]))
  await waitFor(() => expect(router.state.location.search).toEqual({}))
  expect(router.state.location.pathname).toBe('/clients/perfect-score/runs')
  expect(await within(topBar()).findByRole('button', { name: 'Run 21 Dec 2026' })).toBeEnabled()
  expect(screen.getByText(/^No runs yet\. A run is started/)).toBeInTheDocument()
})

test('A missing model setting shows its reason beside the control, and nothing else changes', async () => {
  const reason = '/perfectscore/.env: no value for ANTHROPIC_API_KEY'
  stubApi({
    ...base,
    [`GET ${CLIENT}/runs`]: json(200, noRuns),
    [`GET ${CLIENT}/simulation`]: json(200, simulation('2026-12-21')),
    [`POST ${CLIENT}/simulation/run-next`]: json(503, { detail: reason }),
  })

  const { router } = renderApp('/clients/perfect-score/threads')

  await userEvent.click(
    await within(await screen.findByRole('region', { name: 'Simulation' })).findByRole('button', { name: 'Run 21 Dec 2026' }),
  )

  expect(await within(topBar()).findByRole('alert')).toHaveTextContent(reason)
  expect(router.state.location.pathname).toBe('/clients/perfect-score/threads')
  expect(within(topBar()).getByRole('button', { name: 'Run 21 Dec 2026' })).toBeEnabled()
})

test('A run started elsewhere is named, and the actions wait for it', async () => {
  stubApi({
    ...base,
    [`GET ${CLIENT}/runs`]: json(200, noRuns),
    [`GET ${CLIENT}/simulation`]: json(200, simulation('2026-12-21', '2026-12-21')),
  })

  renderApp('/clients/perfect-score/threads')

  expect(
    await within(await screen.findByRole('region', { name: 'Simulation' })).findByRole('button', {
      name: 'Running 21 Dec 2026…',
    }),
  ).toBeDisabled()
  expect(within(topBar()).getByRole('button', { name: 'Start over' })).toBeDisabled()
})
