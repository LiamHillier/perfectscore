import { useQuery, useSuspenseQuery } from '@tanstack/react-query'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { type ReactNode, useState } from 'react'

import { Scroll } from '@/components/layout'
import { Pill } from '@/components/ui/pill'
import { longDate, sentence } from '@/lib/format'
import { clientQueries, useClient } from '@/lib/queries'
import { cn } from '@/lib/utils'

import {
  count,
  decisionsIn,
  deferredBanner,
  deferredCount,
  dollars,
  type Figure,
  figureCount,
  FIGURES,
  itemId,
  KINDS,
  latestRun,
  newestFirst,
  outcomePill,
  outsideRunsLine,
  ROLE_DOES,
  type Run,
  runLine,
  runStatus,
  runTitle,
  stoppedBanner,
  subLine,
  totals,
} from './runs'

/**
 * Runs: every run, newest first, and for the run picked what it decided and why and what each
 * role cost. Read-only. The latest run is picked on arrival; the run picked is in the address
 * (`/runs?run=2`). It scrolls as one page under the top bar.
 */
export function RunsScreen() {
  const client = useClient()
  const { run: asked } = useSearch({ from: '/clients/$client/runs' })
  const log = useSuspenseQuery(clientQueries.runs(client)).data
  const runs = log.runs
  const picked = runs.find((run) => run.run_id === asked) ?? latestRun(runs)
  const anyDeferred = runs.some((run) => deferredCount(run) > 0)
  const outside = outsideRunsLine(log.outside_runs)

  return (
    <Scroll>
      <div className="flex flex-col gap-6 px-9 pt-8 pb-10">
        <div>
          <h1 className="serif m-0 text-34">Runs</h1>
          <p className="mt-1.5 mb-0 max-w-[720px] text-14 text-fg-secondary">
            One run per Client per day, started from the command line, the schedule or the Run
            button above. Select a run to see what it decided and why.
          </p>
        </div>
        {picked && <Banner runs={runs} run={picked} />}
        <section aria-labelledby="all-runs" className="flex flex-col gap-3">
          <h2 id="all-runs" className="m-0 text-13 font-semibold text-ink">
            All runs
          </h2>
          {runs.length === 0 ? (
            <p className="m-0 rounded-md border border-line bg-white p-5 text-14 text-fg-body">
              No runs yet. A run is started from the command line, the schedule or the Run button
              above, and shows here once it has run.
            </p>
          ) : (
            <RunsTable runs={runs} picked={picked} anyDeferred={anyDeferred} />
          )}
          {outside && <p className="m-0 text-12 text-fg-muted">{outside}</p>}
        </section>
        {picked && <RunDetail key={picked.run_id} runs={runs} run={picked} />}
      </div>
    </Scroll>
  )
}

/** The alert over the run picked, when it stopped or left items deferred. */
function Banner({ runs, run }: { runs: Run[]; run: Run }) {
  const client = useClient()
  const deferred = run.status === 'completed with deferred items'
  const decisions = useQuery({ ...clientQueries.runDecisions(client, run.run_id), enabled: deferred })
  const banner = stoppedBanner(runs, run, client) ?? deferredBanner(runs, run, decisions.data)
  if (banner === null) return null
  const tone = run.status === 'stopped' ? 'danger' : 'warn'
  return (
    <div
      role="alert"
      className={cn(
        'flex flex-wrap items-start justify-between gap-x-6 gap-y-3 rounded-md border px-5 py-[18px]',
        tone === 'danger' ? 'border-danger-line bg-danger-bg' : 'border-warn-line-soft bg-warn-bg',
      )}
    >
      <div className={cn('min-w-0 flex-[1_1_420px]', tone === 'danger' ? 'text-danger-deep' : 'text-warn-deep')}>
        <div className="serif text-24">{banner.title}</div>
        <p className="mt-1.5 mb-0 text-13 leading-5">{banner.body}</p>
      </div>
      <div className="flex flex-wrap gap-2">
        {banner.chips.map((chip) => (
          <span
            key={chip}
            className={cn(
              'rounded border bg-white px-2.5 py-1.5 font-mono text-12 [overflow-wrap:anywhere]',
              tone === 'danger' ? 'border-danger-line text-danger-deep' : 'border-warn-line-soft text-warn-deep',
            )}
          >
            {chip}
          </span>
        ))}
      </div>
    </div>
  )
}

const th = 'border-b border-line px-3.5 py-2.5 text-left text-12 font-medium text-fg-muted'
const thNum = cn(th, 'text-right')
const td = 'border-b border-line px-3.5 py-3 align-top text-13'
const tdNum = cn(td, 'text-right tabular-nums')

function Table({ label, minWidth, children }: { label: string; minWidth: number; children: ReactNode }) {
  return (
    <div className="relative overflow-x-auto rounded-md border border-line bg-white">
      <table aria-label={label} className="w-full border-collapse" style={{ minWidth }}>
        {children}
      </table>
    </div>
  )
}

function RunsTable({ runs, picked, anyDeferred }: { runs: Run[]; picked: Run | undefined; anyDeferred: boolean }) {
  const navigate = useNavigate({ from: '/clients/$client/runs' })
  return (
    <Table label="All runs" minWidth={920}>
      <thead>
        <tr>
          <th scope="col" className={th}>Run</th>
          <th scope="col" className={th}>Status</th>
          <th scope="col" className={thNum}>Prospects</th>
          <th scope="col" className={thNum}>Replies</th>
          <th scope="col" className={thNum}>Drafts</th>
          <th scope="col" className={thNum}>Skipped</th>
          <th scope="col" className={thNum}>Hand-offs</th>
          <th scope="col" className={thNum}>Stops</th>
          {anyDeferred && <th scope="col" className={thNum}>Deferred</th>}
          <th scope="col" className={thNum}>Tokens</th>
          <th scope="col" className={thNum}>Cost</th>
        </tr>
      </thead>
      <tbody>
        {newestFirst(runs).map((run) => {
          const here = run.run_id === picked?.run_id
          const status = runStatus(run)
          const spent = totals(run.usage)
          const deferred = deferredCount(run)
          return (
            <tr key={run.run_id} className={here ? 'bg-page' : undefined}>
              <th scope="row" className={cn(td, 'font-normal')}>
                <button
                  type="button"
                  aria-current={here ? 'true' : undefined}
                  onClick={() => void navigate({ search: { run: run.run_id } })}
                  className="flex min-h-11 flex-col items-start justify-center border-0 bg-transparent p-0 text-left"
                >
                  <span className="text-13 font-medium text-brand underline">{longDate(run.run_date)}</span>
                  <span className="text-12 text-fg-muted">{runLine(runs, run)}</span>
                  {here && <span className="text-12 font-medium text-brand">Showing below</span>}
                </button>
              </th>
              <td className={td}>
                <Pill tone={status.tone} dot>
                  {status.label}
                </Pill>
              </td>
              <td className={tdNum}>{run.prospects_read}</td>
              <td className={tdNum}>{run.replies_read}</td>
              <td className={tdNum}>{figureCount(run, 'drafts')}</td>
              <td className={tdNum}>{figureCount(run, 'skipped')}</td>
              <td className={tdNum}>{figureCount(run, 'handoffs')}</td>
              <td className={tdNum}>{figureCount(run, 'stops')}</td>
              {anyDeferred && (
                <td className={cn(tdNum, deferred > 0 && 'font-medium text-warn-fg')}>{deferred}</td>
              )}
              <td className={tdNum}>{count(spent.tokens)}</td>
              <td className={tdNum}>{dollars(spent.cost)}</td>
            </tr>
          )
        })}
      </tbody>
    </Table>
  )
}

/** The run picked: its figures, its decisions and what each role cost; or, for a stopped run,
 * that it made none. */
function RunDetail({ runs, run }: { runs: Run[]; run: Run }) {
  const stopped = run.status === 'stopped'
  return (
    <section aria-labelledby="run-picked" className="flex flex-col gap-4">
      <div>
        <h2 id="run-picked" className="serif m-0 text-24 font-normal">
          {runTitle(runs, run)}
        </h2>
        <p className="mt-1 mb-0 text-13 text-fg-muted">
          {stopped
            ? 'This run stopped at its first step, so it read nothing and made no decisions.'
            : 'Every Prospect, reply and change it read, with the rule applied and a one-line reason.'}
        </p>
      </div>
      {stopped ? (
        <p className="m-0 rounded-md border border-line bg-white p-5 text-14 text-fg-body">
          No decisions. No model was called, so there are no tokens and no cost.
        </p>
      ) : (
        <Decided run={run} />
      )}
    </section>
  )
}

function Decided({ run }: { run: Run }) {
  const client = useClient()
  const { data: decisions, error } = useQuery(clientQueries.runDecisions(client, run.run_id))
  const [figure, setFigure] = useState<Figure>()
  const spent = totals(run.usage)
  const figures = FIGURES.filter((each) => each.key !== 'deferred' || figureCount(run, 'deferred') > 0)
  const shown = decisions === undefined ? [] : decisionsIn(decisions, figure)

  return (
    <>
      <div className="flex flex-wrap overflow-hidden rounded-md border border-line bg-white">
        {figures.map((each) => {
          const n = figureCount(run, each.key)
          const deferred = each.key === 'deferred'
          return (
            <button
              key={each.key}
              type="button"
              aria-pressed={figure === each.key}
              aria-label={`${each.label}, ${n}`}
              onClick={() => setFigure(figure === each.key ? undefined : each.key)}
              className={cn(
                'flex flex-[1_1_130px] flex-col items-start border-0 border-r border-solid border-line-subtle px-5 pt-[18px] pb-4 text-left',
                deferred ? 'bg-warn-bg text-warn-deep' : figure === each.key ? 'bg-page' : 'bg-white hover:bg-page',
                deferred && figure === each.key && 'outline-2 outline-warn-dot',
              )}
            >
              <span className="serif text-44">{n}</span>
              <span className={cn('flex items-center gap-1.5 text-13', deferred ? 'text-warn-deep' : 'text-fg-secondary')}>
                {each.dot && <span aria-hidden="true" className={cn('size-[7px] rounded-full', each.dot)} />}
                {each.label}
              </span>
            </button>
          )
        })}
        <Tile label="Tokens" value={count(spent.tokens)} />
        <Tile label="Cost" value={dollars(spent.cost)} />
      </div>
      {error ? (
        <p role="alert" className="m-0 text-13 text-danger-fg">
          {error.message}
        </p>
      ) : decisions === undefined ? (
        <p className="m-0 text-13 text-fg-muted">Reading this run's decisions…</p>
      ) : (
        <>
          <DecisionsTable rows={shown} />
          <p className="m-0 text-12 text-fg-muted">
            Showing {shown.length} of {decisions.length} decisions. Select a figure above to show only
            that outcome. A Business name opens its Thread.
          </p>
        </>
      )}
      <CostByRole run={run} />
    </>
  )
}

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-[1_1_130px] flex-col border-r border-line-subtle px-5 pt-[18px] pb-4 last:border-r-0">
      <span className="serif text-30 leading-[44px] text-fg-muted">{value}</span>
      <span className="text-13 text-fg-secondary">{label}</span>
    </div>
  )
}

function DecisionsTable({ rows }: { rows: ReturnType<typeof decisionsIn> }) {
  const client = useClient()
  return (
    <Table label="Decisions" minWidth={820}>
      <thead>
        <tr>
          <th scope="col" className={cn(th, 'w-[7%]')}>ID</th>
          <th scope="col" className={cn(th, 'w-[23%]')}>Business</th>
          <th scope="col" className={cn(th, 'w-[10%]')}>Kind</th>
          <th scope="col" className={cn(th, 'w-[14%]')}>Outcome</th>
          <th scope="col" className={cn(th, 'w-[16%]')}>Rule</th>
          <th scope="col" className={cn(th, 'w-[30%]')}>Reason</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row, index) => {
          const { decision } = row
          const pill = outcomePill(decision.outcome)
          const sub = subLine(row)
          return (
            <tr key={`${decision.item_kind}-${decision.item_id}-${index}`}>
              <td className={cn(td, 'font-mono text-12 text-fg-muted')}>{itemId(decision)}</td>
              <th scope="row" className={cn(td, 'text-left font-normal')}>
                {row.thread ? (
                  <Link
                    to="/clients/$client/threads"
                    params={{ client }}
                    search={{ filter: 'all', thread: row.thread }}
                    className="font-medium text-brand underline"
                  >
                    {decision.subject}
                  </Link>
                ) : (
                  <span className="font-medium text-ink">{decision.subject}</span>
                )}
                {sub && <span className="block text-12 text-fg-muted">{sub}</span>}
              </th>
              <td className={cn(td, 'text-fg-secondary')}>{KINDS[decision.item_kind]}</td>
              <td className={td}>
                <Pill tone={pill.tone} dot={pill.dot}>
                  {pill.label}
                </Pill>
              </td>
              <td className={cn(td, 'text-fg-secondary')}>{decision.rule}</td>
              <td className={cn(td, 'text-fg-body')}>{decision.reason}</td>
            </tr>
          )
        })}
      </tbody>
    </Table>
  )
}

function CostByRole({ run }: { run: Run }) {
  return (
    <section aria-labelledby="cost-by-role" className="flex flex-col gap-3">
      <h2 id="cost-by-role" className="m-0 text-13 font-semibold text-ink">
        Cost by role
      </h2>
      {run.usage.length === 0 ? (
        <p className="m-0 text-13 text-fg-muted">No model was called in this run.</p>
      ) : (
        <Table label="Cost by role" minWidth={760}>
          <thead>
            <tr>
              <th scope="col" className={cn(th, 'w-[14%]')}>Role</th>
              <th scope="col" className={cn(th, 'w-[20%]')}>Model</th>
              <th scope="col" className={cn(th, 'w-[30%]')}>What it does</th>
              <th scope="col" className={cn(thNum, 'w-[8%]')}>Calls</th>
              <th scope="col" className={cn(thNum, 'w-[10%]')}>Tokens in</th>
              <th scope="col" className={cn(thNum, 'w-[10%]')}>Tokens out</th>
              <th scope="col" className={cn(thNum, 'w-[8%]')}>Cost</th>
            </tr>
          </thead>
          <tbody>
            {run.usage.map((role) => (
              <tr key={`${role.role}-${role.model}`}>
                <th scope="row" className={cn(td, 'text-left font-medium')}>
                  {sentence(role.role)}
                </th>
                <td className={cn(td, 'font-mono text-12 text-fg-secondary')}>{role.model}</td>
                <td className={cn(td, 'text-fg-secondary')}>{ROLE_DOES[role.role]}</td>
                <td className={tdNum}>{count(role.calls)}</td>
                <td className={tdNum}>{count(role.input_tokens)}</td>
                <td className={tdNum}>{count(role.output_tokens)}</td>
                <td className={tdNum}>{dollars(role.cost_usd)}</td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </section>
  )
}
