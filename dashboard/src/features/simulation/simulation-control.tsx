import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { useEffect, useRef, useState } from 'react'

import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import {
  clientQueries,
  useClient,
  useRunAgainWithoutFactSheet,
  useRunNextDate,
  useStartOver,
} from '@/lib/queries'
import { cn } from '@/lib/utils'

import {
  nextRun,
  type RunResult,
  runLabel,
  runningLabel,
  runOutcomeLine,
  startOverConfirmation,
} from './simulation'

/** What the control last said: why an action failed, or what a run that ended came to. */
interface Said {
  text: string
  failed: boolean
}

/**
 * The simulation control in the top bar of every screen, for walking a client through the runs:
 * "Run <date>" runs the Client's next inbox date with the real model; once every date has been
 * run, it runs the last again without the Fact sheet (the brief's Run 3); "Start over" clears the
 * walk-through, after asking. While a run is going it names the date and the other actions wait;
 * when it ends, the Runs screen opens on that run and every screen's data is read again. A
 * refusal or a run that stopped says why beside the buttons.
 */
export function SimulationControl() {
  const client = useClient()
  const name = useQuery(clientQueries.name(client)).data?.name ?? client
  const simulation = useQuery(clientQueries.simulation(client)).data
  const runNext = useRunNextDate(client)
  const runWithout = useRunAgainWithoutFactSheet(client)
  const startOver = useStartOver(client)
  const navigate = useNavigate()
  const [asking, setAsking] = useState(false)
  const [said, setSaid] = useState<Said | null>(null)
  useRefreshWhenARunEndsElsewhere(client, simulation?.running ?? null)

  if (simulation === undefined) return null

  const pending = runNext.isPending ? runNext.variables : runWithout.isPending ? runWithout.variables : undefined
  const running = pending ?? simulation.running ?? null
  const busy = running !== null || startOver.isPending
  const next = nextRun(simulation)

  const failed = (error: Error) => setSaid({ text: error.message, failed: true })
  const ended = (result: RunResult) => {
    const line = runOutcomeLine(result, client)
    setSaid(line === null ? null : { text: line, failed: result.status === 'stopped' })
    if (result.run_id !== null && result.run_id !== undefined) {
      void navigate({ to: '/clients/$client/runs', params: { client }, search: { run: result.run_id } })
    }
  }
  const run = () => {
    if (next === null) return
    setSaid(null)
    const mutation = next.kind === 'next' ? runNext : runWithout
    mutation.mutate(next.date, { onSuccess: ended, onError: failed })
  }

  return (
    <section aria-label="Simulation" className="flex flex-wrap items-center gap-2 border-l border-line pl-3">
      {said && (
        <p
          role={said.failed ? 'alert' : 'status'}
          className={cn('m-0 max-w-[420px] text-12', said.failed ? 'text-danger-fg' : 'text-fg-muted')}
        >
          {said.text}
        </p>
      )}
      {running !== null ? (
        <Button size="sm" disabled>
          <Spinner />
          {runningLabel(running)}
        </Button>
      ) : next === null ? (
        <span className="text-12 text-fg-muted">No inbox dates to run</span>
      ) : (
        <Button size="sm" variant={next.kind === 'next' ? 'default' : 'outline'} disabled={busy} onClick={run}>
          {runLabel(next)}
        </Button>
      )}
      <Button size="sm" variant="secondary" disabled={busy} onClick={() => setAsking(true)}>
        Start over
      </Button>
      <ConfirmDialog
        open={asking}
        onOpenChange={setAsking}
        {...startOverConfirmation(name)}
        onConfirm={() => {
          setSaid(null)
          startOver.mutate(undefined, {
            onSuccess: () => void navigate({ to: '/clients/$client/runs', params: { client }, search: {} }),
            onError: failed,
          })
        }}
      />
    </section>
  )
}

/** When a run started elsewhere (another tab) is seen to end, read every screen's data again. */
function useRefreshWhenARunEndsElsewhere(client: string, running: string | null) {
  const queryClient = useQueryClient()
  const was = useRef(running)
  useEffect(() => {
    if (was.current !== null && running === null) {
      void queryClient.invalidateQueries({ queryKey: clientQueries.all(client) })
    }
    was.current = running
  }, [client, running, queryClient])
}

function Spinner() {
  return (
    <svg aria-hidden="true" width="14" height="14" viewBox="0 0 16 16" fill="none" className="animate-spin">
      <circle cx="8" cy="8" r="6" stroke="currentColor" strokeOpacity="0.3" strokeWidth="2" />
      <path d="M14 8a6 6 0 0 0-6-6" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  )
}
