import { useQuery } from '@tanstack/react-query'
import { Link, useRouterState } from '@tanstack/react-router'
import type { ReactNode } from 'react'

import { Pill } from '@/components/ui/pill'
import { latestRun, latestRunPill } from '@/features/runs/runs'
import { SimulationControl } from '@/features/simulation/simulation-control'
import { countsOf } from '@/features/threads/lists'
import { clientQueries, useClient } from '@/lib/queries'

/**
 * What every screen shares: the sidebar with the screens and the Client, and the top bar with the
 * latest run's date and status and the simulation control. The shell is as tall as the window and stays in place; a screen
 * fills the rest under the top bar and scrolls only inside its own parts (see `layout.tsx`).
 */

interface NavItem {
  to: '/threads' | '/runs' | '/setup'
  label: string
  icon: ReactNode
}

const NAV: NavItem[] = [
  {
    to: '/threads',
    label: 'Threads',
    icon: <path d="M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z" />,
  },
  {
    to: '/runs',
    label: 'Runs',
    icon: (
      <>
        <circle cx="8" cy="8" r="5.5" />
        <path d="M8 5v3l2 1.5" />
      </>
    ),
  },
  {
    to: '/setup',
    label: 'Setup',
    icon: (
      <>
        <path d="M2.5 4.5h6M11.5 4.5h2M2.5 11.5h2M7.5 11.5h6" />
        <circle cx="10" cy="4.5" r="1.5" />
        <circle cx="6" cy="11.5" r="1.5" />
      </>
    ),
  },
]

export function Shell({ children }: { children: ReactNode }) {
  const client = useClient()
  const name = useQuery(clientQueries.name(client)).data
  const pathname = useRouterState({ select: (state) => state.location.pathname })
  const screen = NAV.find((item) => pathname.startsWith(item.to))

  return (
    <div className="flex min-h-dvh flex-col bg-page md:h-dvh md:flex-row">
      <nav
        aria-label="Main"
        className="flex shrink-0 flex-col gap-7 bg-ink px-3 py-5 text-white md:w-52 md:overflow-y-auto"
      >
        <div className="px-3 pt-1">
          <span className="serif text-24">Outreach</span>
        </div>
        <div className="flex flex-col gap-0.5">
          {NAV.map((item) => (
            <NavLink key={item.to} item={item} />
          ))}
        </div>
        <div className="mt-auto flex flex-col gap-0.5 border-t border-sidebar-line px-3 pt-4 pb-1">
          <span className="text-12 text-sidebar-dim">Client</span>
          <span className="text-14 leading-5 font-medium">{name?.name ?? client}</span>
          {name?.tagline && (
            <span className="font-mono text-11 text-sidebar-dim">{name.tagline}</span>
          )}
        </div>
      </nav>
      <main className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div className="flex min-h-13 shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-line bg-surface-alt px-9 py-2">
          <div className="text-13 text-fg-muted">
            {name?.name ?? client}
            <span aria-hidden="true" className="mx-1.5">
              /
            </span>
            <span className="font-medium text-ink">{screen?.label}</span>
          </div>
          {/* The right-hand cluster: what holds on every screen, the latest run, then the
              simulation control that runs the next day. */}
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-12 text-fg-muted">Nothing is sent from here</span>
            <LatestRun />
            <SimulationControl />
          </div>
        </div>
        {children}
      </main>
    </div>
  )
}

function NavLink({ item }: { item: NavItem }) {
  const count = useNavCount(item.to)
  return (
    <Link
      to={item.to}
      aria-label={
        count === undefined
          ? item.label
          : `${item.label}, ${count} ${count === 1 ? 'needs' : 'need'} you`
      }
      className="flex min-h-11 items-center gap-2.5 rounded-md px-3 text-14 font-medium text-sidebar-dim no-underline hover:text-white data-[status=active]:bg-sidebar-active data-[status=active]:text-white"
    >
      <svg
        aria-hidden="true"
        width="16"
        height="16"
        viewBox="0 0 16 16"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {item.icon}
      </svg>
      <span>{item.label}</span>
      {count !== undefined && (
        <span className="ml-auto font-mono text-12 text-sidebar-dim">{count}</span>
      )}
    </Link>
  )
}

/** The latest run's date and status, linking to it on the Runs screen. */
function LatestRun() {
  const client = useClient()
  const runs = useQuery(clientQueries.runs(client)).data?.runs
  if (runs === undefined) return null
  const pill = latestRunPill(runs)
  const latest = latestRun(runs)
  return latest === undefined ? (
    <Pill tone={pill.tone} dot>
      {pill.label}
    </Pill>
  ) : (
    <Link to="/runs" search={{ run: latest.run_id }} className="no-underline">
      <Pill tone={pill.tone} dot>
        {pill.label}
      </Pill>
    </Link>
  )
}

/** The count beside a screen's link: for Threads, how many Threads need a person. */
function useNavCount(to: NavItem['to']): number | undefined {
  const client = useClient()
  const threads = useQuery(clientQueries.threads(client)).data
  const outbox = useQuery(clientQueries.outbox(client)).data
  if (to !== '/threads' || threads === undefined) return undefined
  return countsOf(threads, outbox ?? []).needs
}
