import type { Confirmation } from '@/components/ui/confirm-dialog'
import type { Schemas } from '@/lib/api/client'
import { longDate } from '@/lib/format'

import { inClientFolder } from '../runs/runs'

/**
 * The simulation control's wording, composed from where the walk-through stands. The server picks
 * every run's date; these only name it.
 */

export type Simulation = Schemas['Simulation']
export type RunResult = Schemas['RunResult']

/** What the run button does next: run the next inbox date, or the last again without the Fact
 * sheet once every date has been run. Null when the Client has no inbox dates. */
export type NextRun = { kind: 'next'; date: string } | { kind: 'without fact sheet'; date: string }

export function nextRun(simulation: Simulation): NextRun | null {
  if (simulation.next_date) return { kind: 'next', date: simulation.next_date }
  const last = simulation.dates.at(-1)
  return last === undefined ? null : { kind: 'without fact sheet', date: last }
}

/** "Run 21 Dec 2026", or "Run 22 Dec 2026 again without the Fact sheet". */
export function runLabel(run: NextRun): string {
  return run.kind === 'next'
    ? `Run ${longDate(run.date)}`
    : `Run ${longDate(run.date)} again without the Fact sheet`
}

/** "Running 21 Dec 2026…" */
export function runningLabel(date: string): string {
  return `Running ${longDate(date)}…`
}

/** Why a run that ended did not complete, in one line; null when there is nothing to say. */
export function runOutcomeLine(result: RunResult, client: string): string | null {
  const of = `Run of ${longDate(result.run_date)}`
  if (result.run_id === null || result.run_id === undefined) return `Nothing new for ${longDate(result.run_date)}`
  if (result.status === 'stopped' && result.alert) {
    return `${of} stopped: ${result.alert.cause} (${inClientFolder(result.alert.path, client)})`
  }
  return null
}

/** What Start over asks before it clears anything. */
export function startOverConfirmation(name: string): Confirmation {
  return {
    title: 'Start the walk-through over?',
    description:
      `${name}’s memory, its Outbox file, its alerts and its run reports are cleared: every run, ` +
      'Draft, Hand-off and approval. Its rules, Skill, Fact sheet, do-not-contact list and inboxes ' +
      'are not changed. Nothing is sent.',
    confirmLabel: 'Start over',
  }
}
