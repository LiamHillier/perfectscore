import type { Schemas } from '@/lib/api/client'
import { longDate, plural, sentence, shortDate, time } from '@/lib/format'
import { describingFields } from '@/lib/prospect'

/**
 * The Runs screen worked out from the run log and one run's decisions. Every line here is composed
 * from stored fields; no label is stored for a run.
 */

export type Run = Schemas['Run']
export type RunDecision = Schemas['RunDecision']
export type RoleUsage = Schemas['RoleUsage']
export type Outcome = Schemas['Outcome']
type Tone = 'neutral' | 'green' | 'amber' | 'red'

/** The outcomes each figure above the decisions counts. A Draft + Hand-off counts in both. */
export const FIGURES = [
  { key: 'drafts', label: 'Drafts', outcomes: ['draft', 'draft and hand off'], dot: 'bg-brand-dot' },
  { key: 'skipped', label: 'Skipped', outcomes: ['skip'], dot: 'bg-neutral-dot' },
  { key: 'handoffs', label: 'Hand-offs', outcomes: ['hand off', 'draft and hand off'], dot: 'bg-warn-dot' },
  { key: 'stops', label: 'Stops', outcomes: ['stop'], dot: 'bg-danger-dot' },
  { key: 'deferred', label: 'Deferred', outcomes: ['deferred'], dot: null },
] as const satisfies readonly { key: string; label: string; outcomes: readonly Outcome[]; dot: string | null }[]

export type Figure = (typeof FIGURES)[number]['key']

export function isFigure(value: unknown): value is Figure {
  return FIGURES.some((figure) => figure.key === value)
}

/** How many of a run's decisions a figure counts, from its stored counts by outcome. */
export function figureCount(run: Run, figure: Figure): number {
  const outcomes = FIGURES.find((each) => each.key === figure)?.outcomes ?? []
  return outcomes.reduce((sum, outcome) => sum + (run.outcomes?.[outcome] ?? 0), 0)
}

/** The decisions a figure shows; all of them with no figure picked. */
export function decisionsIn(decisions: RunDecision[], figure: Figure | undefined): RunDecision[] {
  if (figure === undefined) return decisions
  const outcomes: readonly Outcome[] = FIGURES.find((each) => each.key === figure)?.outcomes ?? []
  return decisions.filter((row) => outcomes.includes(row.decision.outcome))
}

/** Runs newest first, as the list shows them. */
export function newestFirst(runs: Run[]): Run[] {
  return [...runs].sort((a, b) => b.run_id - a.run_id)
}

/** The latest run: the one started last. */
export function latestRun(runs: Run[]): Run | undefined {
  return runs.reduce<Run | undefined>((latest, run) => (latest && latest.run_id > run.run_id ? latest : run), undefined)
}

/** Which run of its date a run is: 1 for the first. */
export function runOfDate(runs: Run[], run: Run): number {
  return runs.filter((each) => each.run_date === run.run_date && each.run_id <= run.run_id).length
}

/** "Run of 22 Dec 2026", or "Run 2 of 22 Dec 2026" for a repeat run of a date. */
export function runTitle(runs: Run[], run: Run): string {
  const k = runOfDate(runs, run)
  return k === 1 ? `Run of ${longDate(run.run_date)}` : `Run ${k} of ${longDate(run.run_date)}`
}

/** The line under a run's date: what it read, or which run of its date it is. */
export function runLine(runs: Run[], run: Run): string {
  const k = runOfDate(runs, run)
  if (k > 1) return `Run ${k} of this date`
  return `${plural(run.prospects_read, 'Prospect')}, ${plural(run.replies_read, 'reply', 'replies')}`
}

export function deferredCount(run: Run): number {
  return run.outcomes?.deferred ?? 0
}

/** How each run status is shown: what it says of a run, and its tone. One entry per status, so tsc
 * names a status left out. */
const RUN_STATUSES: Record<Schemas['RunStatus'], { said: (run: Run) => string; tone: Tone }> = {
  completed: { said: () => 'completed', tone: 'green' },
  'completed with deferred items': { said: (run) => `completed, ${deferredCount(run)} deferred`, tone: 'amber' },
  stopped: { said: () => 'stopped', tone: 'red' },
}

/** The status pill of a run in the list. */
export function runStatus(run: Run): { label: string; tone: Tone } {
  const { said, tone } = RUN_STATUSES[run.status]
  return { label: sentence(said(run)), tone }
}

/** The latest run's date and status, as the top bar shows it on every screen. */
export function latestRunPill(runs: Run[]): { label: string; tone: Tone } {
  const run = latestRun(runs)
  if (run === undefined) return { label: 'No runs yet', tone: 'neutral' }
  const { said, tone } = RUN_STATUSES[run.status]
  return { label: `Run of ${longDate(run.run_date)} ${said(run)}`, tone }
}

/** Calls, tokens and cost summed over roles. */
export function totals(usage: RoleUsage[]): { calls: number; tokens: number; cost: number } {
  return usage.reduce(
    (sum, role) => ({
      calls: sum.calls + role.calls,
      tokens: sum.tokens + role.input_tokens + role.output_tokens,
      cost: sum.cost + role.cost_usd,
    }),
    { calls: 0, tokens: 0, cost: 0 },
  )
}

/** "12,345" */
export function count(value: number): string {
  return value.toLocaleString('en-US')
}

/** "$1.50"; a cost under ten cents keeps a third decimal place ("$0.038"), so it is not hidden. */
export function dollars(value: number): string {
  if (value > 0 && value < 0.1) return `$${value.toFixed(3)}`
  return `$${value.toFixed(2)}`
}

/** What drafting from Guidance outside the runs cost, on one line; null when nothing was drafted. */
export function outsideRunsLine(usage: RoleUsage[]): string | null {
  if (usage.length === 0) return null
  const { calls, tokens, cost } = totals(usage)
  return `Drafting from Guidance outside the runs: ${plural(calls, 'call')}, ${count(tokens)} tokens, ${dollars(cost)}`
}

/** What each role is for: fixed text, the same for every run and every Client. */
export const ROLE_DOES: Record<Schemas['Role'], string> = {
  decider: 'Judges Prospects and reads replies',
  writer: 'Writes first emails and replies',
  reviewer: 'Checks each Draft against the Fact sheet',
  brief_reader: 'Reads a brief and proposes a new Client’s setup',
}

/** The alert file's path inside the Client's folder, when it is there; else the whole path. */
export function inClientFolder(path: string, client: string): string {
  const parts = path.split(/[\\/]/)
  const at = parts.lastIndexOf(client)
  return at >= 0 && at < parts.length - 1 ? parts.slice(at + 1).join('/') : path
}

/** The run's name in a sentence: "The latest run", "The run of 22 Dec 2026", or "Run 2 of …". */
function runName(runs: Run[], run: Run): string {
  if (latestRun(runs)?.run_id === run.run_id) return 'The latest run'
  const title = runTitle(runs, run)
  return title.startsWith('Run of') ? `The run of ${longDate(run.run_date)}` : title
}

/** The banner over a stopped run: what stopped it, and where its alert file is. */
export function stoppedBanner(runs: Run[], run: Run, client: string): { title: string; body: string; chips: string[] } | null {
  const alert = run.alert
  if (run.status !== 'stopped' || !alert) return null
  const file = inClientFolder(alert.path, client)
  return {
    title: `${runName(runs, run)} stopped: ${alert.cause} (${file})`,
    body: `${runTitle(runs, run)} stopped before any model call. Nothing was drafted, and memory, the Approval queue and the Outbox are unchanged. Fix ${file} and run the date again.`,
    chips: [inClientFolder(alert.file, client)],
  }
}

/** The rule a decision deferred because a model gave no usable answer names. */
const MODEL_ERROR = 'Model error'

/** The banner over a run that completed with deferred items: each item, its role and its rule. */
export function deferredBanner(
  runs: Run[],
  run: Run,
  decisions: RunDecision[] | undefined,
): { title: string; body: string; chips: string[] } | null {
  const n = deferredCount(run)
  if (run.status !== 'completed with deferred items' || n === 0) return null
  const one = n === 1
  const deferred = (decisions ?? []).filter((row) => row.decision.outcome === 'deferred')
  // A model call that failed, or a Thread a person changed while the run was drafting for it.
  const why = deferred.every((row) => row.decision.rule === MODEL_ERROR)
    ? `${one ? 'One model call' : `${n} model calls`} failed`
    : 'A model call failed or a person changed a Thread during the run'
  return {
    title: `${runName(runs, run)} finished with ${plural(n, 'item')} deferred`,
    body: `${why}, so ${one ? 'that item was' : 'those items were'} left for later and the rest of the run carried on. Nothing was drafted for ${one ? 'it' : 'them'}. Run ${longDate(run.run_date)} again to pick ${one ? 'it' : 'them'} up; nothing else is repeated.`,
    chips: deferred.map((row) =>
      [itemId(row), row.decision.role ? sentence(row.decision.role) : null, row.decision.rule.toLowerCase()]
        .filter(Boolean)
        .join(' · '),
    ),
  }
}

/** The short id a decision row shows: the Prospect or Thread it is about. A reply's is the Thread
 * the row carries; a reply naming no Thread anyone has shows its whole identifier. */
export function itemId(row: RunDecision): string {
  const { decision } = row
  switch (decision.item_kind) {
    case 'reply':
      return row.thread ?? decision.item_id
    case 'fact change':
      return 'Fact'
    case 'draft':
      return `Draft ${decision.item_id}`
    default:
      return decision.item_id
  }
}

export const KINDS: Record<Schemas['ItemKind'], string> = {
  prospect: 'Prospect',
  reply: 'Reply',
  'fact change': 'Change',
  draft: 'Draft',
  thread: 'Thread',
}

/** The line under a decision's Business: for a Prospect, the values of the Client's own fields in
 * the order its rules file maps them; when a reply came; or what kind of item it is. */
export function subLine(row: RunDecision): string | null {
  switch (row.decision.item_kind) {
    case 'prospect': {
      const values = describingFields(row.fields).map((field) => field.value)
      return values.length > 0 ? sentence(values.join(' · ')) : null
    }
    case 'reply':
      return row.received_at ? `Reply received ${shortDate(row.received_at)}, ${time(row.received_at)}` : null
    case 'fact change':
      return 'Fact sheet change'
    case 'draft':
    case 'thread':
      return null
  }
}

/** The outcome pill on a decision row. */
export function outcomePill(outcome: Outcome): { label: string; tone: Tone; dot: boolean } {
  switch (outcome) {
    case 'draft':
      return { label: 'Draft', tone: 'green', dot: true }
    case 'skip':
      return { label: 'Skipped', tone: 'neutral', dot: true }
    case 'hand off':
      return { label: 'Hand-off', tone: 'amber', dot: true }
    case 'draft and hand off':
      return { label: 'Draft + Hand-off', tone: 'amber', dot: true }
    case 'stop':
      return { label: 'Stop', tone: 'red', dot: true }
    case 'fact changed':
      return { label: 'Updated', tone: 'neutral', dot: true }
    case 'deferred':
      return { label: 'Deferred', tone: 'amber', dot: true }
    case 'withdrawn':
      return { label: 'Withdrawn', tone: 'neutral', dot: true }
    case 'eligible':
      return { label: 'Eligible', tone: 'neutral', dot: true }
  }
}
