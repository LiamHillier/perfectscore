import { useQuery } from '@tanstack/react-query'
import { Link, useParams, useRouterState } from '@tanstack/react-router'
import type { ReactNode } from 'react'

import { Pill } from '@/components/ui/pill'
import { latestRun, latestRunPill } from '@/features/runs/runs'
import { SimulationControl } from '@/features/simulation/simulation-control'
import { countsOf } from '@/features/threads/lists'
import { clientListQuery, clientQueries, useClient } from '@/lib/queries'

/**
 * What every screen shares: the sidebar with the picked Client's screens, the Client switcher and
 * New Client, and the top bar with the latest run's date and status and the simulation control.
 * The shell is as tall as the window and stays in place; a screen fills the rest under the top
 * bar and scrolls only inside its own parts (see `layout.tsx`).
 */

/** A Client's screens, each kept in the address with the Client it is for. */
type Screen = '/clients/$client/threads' | '/clients/$client/runs' | '/clients/$client/setup'

interface NavItem {
  to: Screen
  label: string
  icon: ReactNode
}

const NAV: NavItem[] = [
  {
    to: '/clients/$client/threads',
    label: 'Threads',
    icon: <path d="M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z" />,
  },
  {
    to: '/clients/$client/runs',
    label: 'Runs',
    icon: (
      <>
        <circle cx="8" cy="8" r="5.5" />
        <path d="M8 5v3l2 1.5" />
      </>
    ),
  },
  {
    to: '/clients/$client/setup',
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
  // The Client picked, from the address; none on New Client.
  const { client } = useParams({ strict: false })
  const screen = useScreen()

  return (
    <div className="flex min-h-dvh flex-col bg-page md:h-dvh md:flex-row">
      <nav
        aria-label="Main"
        className="relative flex shrink-0 flex-col gap-7 bg-ink px-3 py-5 text-white md:w-52 md:overflow-y-auto"
      >
        <div className="px-3 pt-1">
          <span className="serif text-24">Outreach</span>
        </div>
        {client !== undefined && (
          <div className="flex flex-col gap-0.5">
            {NAV.map((item) => (
              <NavLink key={item.to} item={item} client={client} />
            ))}
          </div>
        )}
        <ClientSwitcher screen={screen?.to ?? '/clients/$client/threads'} />
      </nav>
      <main className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div className="flex min-h-13 shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-line bg-surface-alt px-9 py-2">
          {client === undefined ? (
            <div className="text-13 font-medium text-ink">New Client</div>
          ) : (
            <Breadcrumb client={client} screen={screen?.label} />
          )}
          {/* The right-hand cluster: what holds on every screen, the latest run, then the
              simulation control that runs the next day. */}
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-12 text-fg-muted">Nothing is sent from here</span>
            {client !== undefined && (
              <>
                <LatestRun />
                {/* One per Client: what it said about one Client is not shown for another. */}
                <SimulationControl key={client} />
              </>
            )}
          </div>
        </div>
        {children}
      </main>
    </div>
  )
}

/** The Client's screen being shown, if one is. */
function useScreen(): NavItem | undefined {
  const routes = useRouterState({ select: (state) => state.matches.map((match) => match.routeId) })
  return NAV.find((item) => (routes as string[]).includes(item.to))
}

function Breadcrumb({ client, screen }: { client: string; screen: string | undefined }) {
  const name = useQuery(clientQueries.name(client)).data?.name ?? client
  return (
    <div className="text-13 text-fg-muted">
      {name}
      <span aria-hidden="true" className="mx-1.5">
        /
      </span>
      <span className="font-medium text-ink">{screen}</span>
    </div>
  )
}

/**
 * Every Client in the clients folder, each by its name and short line, and New Client. Picking
 * another Client opens the same screen for it; the one picked is marked.
 */
function ClientSwitcher({ screen }: { screen: Screen }) {
  const clients = useQuery(clientListQuery).data?.clients ?? []
  return (
    <div
      role="group"
      aria-label="Clients"
      className="mt-auto flex flex-col gap-0.5 border-t border-sidebar-line pt-4 pb-1"
    >
      <span className="px-3 pb-1 text-12 text-sidebar-dim">Clients</span>
      {clients.map((listed) => (
        // The picked Client's link opens the screen shown, so the router marks it as the page.
        <Link
          key={listed.client}
          to={screen}
          params={{ client: listed.client }}
          title={listed.problem ?? undefined}
          className="flex min-h-11 flex-col justify-center rounded-md px-3 py-1.5 text-sidebar-dim no-underline hover:text-white data-[status=active]:bg-sidebar-active data-[status=active]:text-white"
        >
          <span className="text-14 leading-5 font-medium">{listed.name}</span>
          {listed.problem !== null ? (
            <span className="text-11 text-sidebar-dim">Identity file is not valid</span>
          ) : (
            listed.tagline && <span className="font-mono text-11 text-sidebar-dim">{listed.tagline}</span>
          )}
        </Link>
      ))}
      <Link
        to="/new-client"
        className="flex min-h-11 items-center gap-2.5 rounded-md px-3 text-14 font-medium text-sidebar-dim no-underline hover:text-white data-[status=active]:bg-sidebar-active data-[status=active]:text-white"
      >
        <Icon>
          <path d="M8 3.5v9M3.5 8h9" />
        </Icon>
        <span>New Client</span>
      </Link>
    </div>
  )
}

function Icon({ children }: { children: ReactNode }) {
  return (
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
      {children}
    </svg>
  )
}

function NavLink({ item, client }: { item: NavItem; client: string }) {
  const count = useNavCount(item.to, client)
  return (
    <Link
      to={item.to}
      params={{ client }}
      aria-label={
        count === undefined
          ? item.label
          : `${item.label}, ${count} ${count === 1 ? 'needs' : 'need'} you`
      }
      className="flex min-h-11 items-center gap-2.5 rounded-md px-3 text-14 font-medium text-sidebar-dim no-underline hover:text-white data-[status=active]:bg-sidebar-active data-[status=active]:text-white"
    >
      <Icon>{item.icon}</Icon>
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
    <Link to="/clients/$client/runs" params={{ client }} search={{ run: latest.run_id }} className="no-underline">
      <Pill tone={pill.tone} dot>
        {pill.label}
      </Pill>
    </Link>
  )
}

/** The count beside a screen's link: for Threads, how many Threads need a person. */
function useNavCount(to: NavItem['to'], client: string): number | undefined {
  const threads = useQuery(clientQueries.threads(client)).data
  const outbox = useQuery(clientQueries.outbox(client)).data
  if (to !== '/clients/$client/threads' || threads === undefined) return undefined
  return countsOf(threads, outbox ?? []).needs
}
