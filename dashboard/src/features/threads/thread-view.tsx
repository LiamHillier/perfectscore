import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useEffect, useId, useState } from 'react'

import { Scroll } from '@/components/layout'
import { Button, Kbd } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Pill } from '@/components/ui/pill'
import { longDate, sentence, shortDate, time } from '@/lib/format'
import {
  clientQueries,
  useApprove,
  useClient,
  useDraftFromHandoff,
  useEdit,
  useReject,
  useResolveHandoff,
} from '@/lib/queries'

import { handOffPill } from './lists'
import {
  businessDetails,
  closeConfirmation,
  type Decided,
  type Draft,
  type DraftKind,
  draftConfirmation,
  draftLines,
  draftStatus,
  failure,
  type HandOff,
  handOffAction,
  handOffExplanation,
  handOffState,
  type HandOffState,
  handOffWhy,
  leftOutLine,
  type Message,
  openedBy,
  paragraphs,
  preview,
  prospectLines,
  resolvedLines,
  shownDraft,
  type Stop,
  type Thread,
  type ThreadDraft,
  threadAddress,
  timeline,
  type TimelineItem,
} from './thread'

/** One Thread: its messages in order under date markers, then what waits for a person (its open
 * Hand-offs, then its Draft), and beside them the Business and how the Draft was made. */
export function ThreadView({
  thread: name,
  decided,
  onDecided,
}: {
  thread: string
  decided: ReadonlyMap<number, Decided>
  onDecided: (draftId: number, result: Decided) => void
}) {
  const client = useClient()
  const clientName = useQuery(clientQueries.name(client)).data?.name ?? client
  const { data: thread, error } = useQuery(clientQueries.thread(client, name))
  const runs = useQuery(clientQueries.runs(client)).data?.runs
  const runDates = new Map(runs?.map((run) => [run.run_id, run.run_date]))
  const waitingHeading = useId()

  if (error) {
    return (
      <p role="alert" className="m-0 px-8 py-7 text-13 text-danger-fg">
        {error.message}
      </p>
    )
  }
  if (thread === undefined) {
    return <p className="m-0 px-8 py-7 text-13 text-fg-muted">Opening {name}…</p>
  }

  const shown = shownDraft(thread, decided)
  const { items, waiting } = timeline(thread, shown, runDates, decided)
  const open = thread.handoffs.filter((handOff) => handOff.status === 'open')
  const latestEmail = thread.messages.findLast((message) => message.kind === 'email')
  const aboutEmail =
    shown === undefined && latestEmail
      ? thread.drafts.find((written) => written.draft.id === latestEmail.draft_id)
      : undefined

  const show = (item: TimelineItem) => {
    switch (item.kind) {
      case 'date':
        return (
          <div key={item.key} className="self-center">
            <Pill>{item.label}</Pill>
          </div>
        )
      case 'email':
        return (
          <EmailCard
            key={item.key}
            clientName={clientName}
            businessName={thread.business.name}
            message={item.message}
            folded={item.folded}
            marks={item.marks}
          />
        )
      case 'earlier':
        return <EarlierDraftCard key={item.key} clientName={clientName} draft={item.written.draft} />
      case 'failed':
        return <FailedDraftCard key={item.key} clientName={clientName} draft={item.draft} />
      case 'handoff':
        switch (item.state) {
          case 'open':
          case 'follow-up owed':
            return (
              <HandOffCard
                key={item.key}
                thread={thread}
                handOff={item.handOff}
                state={item.state}
                failedAbove={item.failedAbove}
                marked={item.marked}
              />
            )
          case 'answered':
            return <AnsweredHandOff key={item.key} thread={thread} handOff={item.handOff} />
          case 'resolved':
            return <ResolvedHandOff key={item.key} handOff={item.handOff} />
        }
        return null
      case 'stop':
        return <StopCard key={item.key} />
      case 'draft':
        return (
          <DraftCard
            key={item.key}
            clientName={clientName}
            unsubscribeLine={thread.unsubscribe_line}
            written={item.written}
            leftOut={leftOutLine(thread, item.written.draft)}
            decided={decided.get(item.written.draft.id)}
            onDecided={onDecided}
          />
        )
    }
  }

  // With room for both (the design's 440px and 280px), the Thread and the panel beside it each
  // scroll on their own. Without it the panel goes under the Thread and they scroll together.
  return (
    <Scroll className="@container">
      <div className="@min-[720px]:flex @min-[720px]:h-full">
        <Scroll className="@min-[720px]:flex-[3_1_440px]">
          <section aria-label="Thread" className="flex flex-col gap-4 px-8 pt-7 pb-8">
            <div>
              <div className="font-mono text-12 text-fg-muted">
                {[thread.business.thread, threadAddress(thread)].filter(Boolean).join(' · ')}
              </div>
              <h2 className="serif mt-1 mb-0 text-30">{thread.business.name}</h2>
            </div>
            {items.map(show)}
            {waiting.length > 0 && (
              <section
                aria-labelledby={waitingHeading}
                className="flex flex-col gap-4 border-t border-line pt-5"
              >
                <h3 id={waitingHeading} className="m-0 text-13 font-semibold text-ink">
                  Waiting for you
                </h3>
                {waiting.map(show)}
              </section>
            )}
            {shown === undefined && open.length === 0 && (
              <p className="m-0 text-13 text-fg-muted">
                {thread.messages.at(-1)?.kind === 'email' ? 'No reply yet. ' : ''}Nothing is waiting
                for you on this Thread.
              </p>
            )}
          </section>
        </Scroll>
        <Scroll className="border-t border-line bg-white @min-[720px]:flex-[1_1_280px] @min-[720px]:border-t-0 @min-[720px]:border-l">
          <Aside
            thread={thread}
            written={shown ?? aboutEmail}
            heading={shown ? 'This Draft' : 'This email'}
            handOff={open[0]}
            runDates={runDates}
          />
        </Scroll>
      </div>
    </Scroll>
  )
}

/** An email the Client approved, named by its Draft's kind, or a reply the Business sent, which
 * has no subject. */
function EmailCard({
  clientName,
  businessName,
  message,
  folded: foldedAtFirst,
  marks = [],
}: {
  clientName: string
  businessName: string
  message: Message
  folded: boolean
  marks?: string[]
}) {
  const [folded, setFolded] = useState(foldedAtFirst)
  const received = message.kind === 'reply'
  const when = `${shortDate(message.at)}, ${time(message.at)}`
  return (
    <article
      className={
        received
          ? 'rounded-md border border-transparent bg-neutral-bg px-5 py-[18px]'
          : 'rounded-md border border-line bg-white px-5 py-[18px]'
      }
    >
      <div className="flex flex-wrap justify-between gap-2 text-12 font-medium">
        <span className="text-ink">
          {received
            ? `${businessName} · reply received`
            : `${clientName} · ${message.draft_kind ?? 'email'}`}
        </span>
        <span className="text-fg-muted">
          {received ? `Received ${when}` : `Approved ${when} · in the Outbox`}
        </span>
      </div>
      {message.subject !== null && (
        <div className="mt-2 text-14 font-medium">{message.subject}</div>
      )}
      {folded ? (
        <>
          <p className="mt-0.5 mb-0 text-14 text-fg-secondary">{preview(message.text)}</p>
          <Button variant="link" size="link" onClick={() => setFolded(false)}>
            Show full email
          </Button>
        </>
      ) : (
        <EmailBody text={message.text} className="mt-2.5" ours={!received} marks={marks} />
      )}
    </article>
  )
}

/** An email's text in paragraphs. `marks` are words to highlight, as a Hand-off's question. */
function EmailBody({
  text,
  className = '',
  ours = true,
  marks = [],
}: {
  text: string
  className?: string
  ours?: boolean
  marks?: string[]
}) {
  return (
    <div className={`flex flex-col gap-2.5 text-14 text-fg-body ${className}`}>
      {paragraphs(text, ours).map((block, index) => (
        <p key={index} className={block.unsubscribe ? 'm-0 text-13 text-fg-muted' : 'm-0'}>
          {block.lines.map((line, at) => (
            <span key={at}>
              {at > 0 && <br />}
              <Marked text={line} marks={marks} />
            </span>
          ))}
        </p>
      ))}
    </div>
  )
}

/** A line of text with each of `marks` found in it highlighted. */
function Marked({ text, marks }: { text: string; marks: string[] }) {
  const mark = marks.find((quote) => text.includes(quote))
  if (mark === undefined) return text
  const at = text.indexOf(mark)
  return (
    <>
      {text.slice(0, at)}
      <mark className="rounded-[3px] bg-warn-bg px-[3px] py-px text-inherit">{mark}</mark>
      <Marked text={text.slice(at + mark.length)} marks={marks} />
    </>
  )
}

/** The Draft shown: waiting, with its actions and what it leaves out for an open Hand-off above
 * them, or decided here, with its result. */
function DraftCard({
  clientName,
  unsubscribeLine,
  written,
  leftOut,
  decided,
  onDecided,
}: {
  clientName: string
  unsubscribeLine: string
  written: ThreadDraft
  leftOut: string | null
  decided: Decided | undefined
  onDecided: (draftId: number, result: Decided) => void
}) {
  const client = useClient()
  const approve = useApprove(client)
  const reject = useReject(client)
  const [editing, setEditing] = useState(false)
  // Approving or rejecting cannot be undone, so each asks first.
  const [asking, setAsking] = useState<'approved' | 'rejected'>()
  const { draft } = written
  const status =
    decided?.action === 'approved' || decided?.action === 'rejected' ? decided.action : draft.status
  const waiting = status === 'queued'
  const pending = approve.isPending || reject.isPending
  const pill = draftStatus(status)

  const ask = (action: 'approved' | 'rejected') => {
    if (!waiting || pending || editing) return
    setAsking(action)
  }

  const act = (action: 'approved' | 'rejected') => {
    if (!waiting || pending || editing) return
    const mutation = action === 'approved' ? approve : reject
    mutation.mutate(draft.id, {
      onSuccess: () => onDecided(draft.id, { action }),
      onError: (error) => onDecided(draft.id, { action: 'refused', reason: error.message }),
    })
  }

  // The design's key hints: A and R ask to approve or reject the Draft shown, but not while it
  // is edited or while a question is open.
  useEffect(() => {
    if (!waiting || editing || asking) return
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.repeat || event.altKey || event.ctrlKey || event.metaKey)
        return
      const target = event.target as HTMLElement | null
      if (target?.closest('input, textarea, select, [contenteditable="true"]')) return
      const key = event.key.toLowerCase()
      if (key === 'a') ask('approved')
      if (key === 'r') ask('rejected')
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  return (
    <article
      aria-label="Draft"
      className="flex flex-col gap-3.5 rounded-md border border-dashed border-brand bg-white p-5 shadow-draft"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-12 font-medium text-ink">{kindOf(clientName, draft.kind)}</span>
        <Pill tone={pill.tone}>{pill.label}</Pill>
      </div>
      <Addressed draft={draft} />
      {waiting && editing ? (
        // The editor has its own Save and Cancel in place of the actions below.
        <DraftEditor written={written} unsubscribeLine={unsubscribeLine} onDone={() => setEditing(false)} />
      ) : (
        <>
          <EmailBody text={draft.text} className="border-t border-line pt-3.5" />
          {draft.writer_text && <WritersVersion text={draft.writer_text} />}
          {decided?.action === 'refused' && (
            <div role="alert" className="flex flex-col gap-1 rounded bg-danger-bg px-3.5 py-3">
              <span className="text-12 font-medium text-danger-fg">
                Not approved · nothing was written to the Outbox
              </span>
              <span className="text-14 text-danger-deep">{decided.reason}</span>
            </div>
          )}
          {waiting && leftOut && (
            <p className="m-0 rounded bg-warn-bg px-3.5 py-3 text-13 text-warn-deep">{leftOut}</p>
          )}
          {waiting ? (
            <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-3 border-t border-line pt-3.5">
              <p className="m-0 flex-[1_1_200px] text-13 text-fg-muted">
                Approving writes this email to the Outbox file. It is not sent.
              </p>
              <div className="flex gap-2.5">
                <Button variant="secondary" disabled={pending} onClick={() => setEditing(true)}>
                  Edit
                </Button>
                <Button variant="secondary" disabled={pending} onClick={() => ask('rejected')}>
                  Reject <Kbd className="bg-neutral-bg text-neutral-fg">R</Kbd>
                </Button>
                <Button disabled={pending} onClick={() => ask('approved')}>
                  Approve <Kbd className="bg-white/20 text-white">A</Kbd>
                </Button>
              </div>
              <ConfirmDialog
                open={asking !== undefined}
                onOpenChange={(open) => {
                  if (!open) setAsking(undefined)
                }}
                {...draftConfirmation(asking ?? 'approved', draft)}
                onConfirm={() => {
                  if (asking) act(asking)
                }}
              />
            </div>
          ) : (
            <p role="status" className="m-0 border-t border-line pt-3.5 text-13 text-fg-secondary">
              {status === 'approved' && 'Approved just now and written to the Outbox file. It was not sent.'}
              {status === 'rejected' && 'Rejected. Nothing was written to the Outbox.'}
              {status !== 'approved' && status !== 'rejected' && `This Draft is ${status}. It can no longer be approved.`}
            </p>
          )}
        </>
      )}
    </article>
  )
}

/** The Writer's own text of a Draft a person edited, folded behind a link. */
function WritersVersion({ text }: { text: string }) {
  const [shown, setShown] = useState(false)
  return (
    <div className="flex flex-col items-start gap-2.5">
      <Button variant="link" size="link" aria-expanded={shown} onClick={() => setShown(!shown)}>
        {shown ? "Hide the Writer's version" : "Show the Writer's version"}
      </Button>
      {shown && (
        <div className="flex w-full flex-col gap-2.5 rounded bg-page px-3.5 py-3">
          <span className="text-12 font-medium text-fg-muted">
            The Writer's version, before a person edited it
          </span>
          <EmailBody text={text} />
        </div>
      )}
    </div>
  )
}

/**
 * A waiting Draft's body in a text box, with Save and Cancel. The subject above and the
 * unsubscribe line below are shown but cannot be edited: code keeps them. A refused edit shows
 * why beside the buttons and leaves the box as typed, so it can be fixed and saved again.
 */
function DraftEditor({
  written,
  unsubscribeLine,
  onDone,
}: {
  written: ThreadDraft
  unsubscribeLine: string
  onDone: () => void
}) {
  const client = useClient()
  const edit = useEdit(client)
  const { draft } = written
  const [body, setBody] = useState(written.body)
  const [refusal, setRefusal] = useState<string>()
  const id = `draft-${draft.id}-body`

  const save = () => {
    if (edit.isPending) return
    edit.mutate(
      { draftId: draft.id, body },
      { onSuccess: onDone, onError: (error) => setRefusal(error.message) },
    )
  }

  return (
    <>
      <div className="flex flex-col gap-2 border-t border-line pt-3.5">
        <label htmlFor={id} className="text-13 text-fg-secondary">
          Body
        </label>
        <textarea
          id={id}
          value={body}
          onChange={(event) => setBody(event.target.value)}
          rows={Math.min(Math.max(body.split('\n').length + 1, 6), 20)}
          className="w-full resize-y rounded-md border border-line-input bg-white px-3 py-2.5 text-14 text-fg-body"
        />
        {unsubscribeLine && <p className="m-0 text-13 text-fg-muted">{unsubscribeLine}</p>}
      </div>
      {refusal !== undefined && (
        <div role="alert" className="flex flex-col gap-1 rounded bg-danger-bg px-3.5 py-3">
          <span className="text-12 font-medium text-danger-fg">Not saved · the Draft is unchanged</span>
          <span className="text-14 text-danger-deep">{refusal}</span>
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-3 border-t border-line pt-3.5">
        <p className="m-0 flex-[1_1_200px] text-13 text-fg-muted">
          Code keeps the subject and the unsubscribe line. Saving runs the code checks on your
          words; the Reviewer is not asked again.
        </p>
        <div className="flex gap-2.5">
          <Button variant="secondary" disabled={edit.isPending} onClick={onDone}>
            Cancel
          </Button>
          <Button disabled={edit.isPending} onClick={save}>
            Save
          </Button>
        </div>
      </div>
    </>
  )
}

function Aside({
  thread,
  written,
  heading,
  handOff,
  runDates,
}: {
  thread: Thread
  written: ThreadDraft | undefined
  heading: string
  handOff: HandOff | undefined
  runDates: ReadonlyMap<number, string>
}) {
  const prospects = prospectLines(thread)
  return (
    <aside className="flex flex-col gap-7 px-6 pt-7 pb-8">
      <div className="flex flex-col gap-3">
        <h2 className="m-0 text-13 font-semibold text-ink">Business</h2>
        <dl className="m-0 grid grid-cols-[68px_minmax(0,1fr)] gap-x-3 gap-y-2.5 text-13">
          {businessDetails(thread).map((detail) => (
            <Detail key={detail.label} label={detail.label}>
              {detail.mono ? (
                <span className="font-mono text-12">{detail.value}</span>
              ) : (
                detail.value
              )}
            </Detail>
          ))}
          {prospects.length > 0 && (
            <Detail label="Prospects">
              {prospects.map((line) => (
                <span key={line} className="block">
                  {line}
                </span>
              ))}
            </Detail>
          )}
        </dl>
      </div>
      {handOff && (
        <div className="flex flex-col gap-3">
          <h2 className="m-0 text-13 font-semibold text-ink">This Hand-off</h2>
          <Line label="Opened by">{openedBy(handOff, runDates)}</Line>
          <Line label="Why">{handOffWhy(handOff)}</Line>
          {handOffState(thread, handOff) === 'answered' && (
            <Line label="Now">Answered. Resolves when the Draft is approved.</Line>
          )}
        </div>
      )}
      {thread.stop && <StopLines stop={thread.stop} />}
      {written && <DraftLines heading={heading} written={written} />}
    </aside>
  )
}

function Detail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt className="text-fg-muted">{label}</dt>
      <dd className="m-0 [overflow-wrap:anywhere] text-ink">{children}</dd>
    </>
  )
}

function StopLines({ stop }: { stop: Stop }) {
  return (
    <div className="flex flex-col gap-3">
      <h2 className="m-0 text-13 font-semibold text-ink">This Stop</h2>
      <Line label="Opened by">The run of {longDate(stop.suppressed_on)}</Line>
      <Line label="Why">{stop.reason}</Line>
    </div>
  )
}

function DraftLines({ heading, written }: { heading: string; written: ThreadDraft }) {
  const lines = draftLines(written)
  if (lines === null) return null
  return (
    <div className="flex flex-col gap-3">
      <h2 className="m-0 text-13 font-semibold text-ink">{heading}</h2>
      {lines.why && <Line label="Why">{lines.why}</Line>}
      <Line label="Checked">{lines.checked}</Line>
      <Line label="Written from">{lines.writtenFrom}</Line>
      {lines.facts.length > 0 && (
        <ul aria-label="Facts used" className="m-0 flex list-none flex-wrap gap-1.5 p-0">
          {lines.facts.map((fact) => (
            <li
              key={fact}
              className="rounded border border-line-subtle bg-page px-2 py-[3px] text-12 text-neutral-fg"
            >
              {fact}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Line({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <div className="text-12 text-fg-muted">{label}</div>
      <div className="text-13 text-ink">{children}</div>
    </div>
  )
}

/** The heading of a card for a Draft the Client wrote, from its kind: a first email, a draft
 * reply or a draft follow-up. */
function kindOf(clientName: string, kind: DraftKind): string {
  return `${clientName} · ${kind === 'first email' ? kind : `draft ${kind}`}`
}

function Addressed({ draft }: { draft: Draft }) {
  return (
    <dl className="m-0 grid grid-cols-[60px_1fr] gap-x-3 gap-y-1.5 text-13">
      <dt className="text-fg-muted">To</dt>
      <dd className="m-0 font-mono text-12 leading-[18px]">{draft.recipient}</dd>
      <dt className="text-fg-muted">Subject</dt>
      <dd className="m-0 font-medium">{draft.subject}</dd>
    </dl>
  )
}

/** A Draft that never went out (withdrawn, rejected, or failed and no longer on an open
 * Hand-off), folded, with the design's neutral pill. */
function EarlierDraftCard({ clientName, draft }: { clientName: string; draft: Draft }) {
  const [folded, setFolded] = useState(true)
  const failed = draft.status === 'failed' ? failure(draft) : undefined
  return (
    <article
      aria-label="Earlier Draft"
      className="flex flex-col gap-2.5 rounded-md border border-line bg-white px-5 py-[18px]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-12 font-medium text-ink">{kindOf(clientName, draft.kind)}</span>
        <Pill>{sentence(draft.status)}</Pill>
      </div>
      <div className="text-14 font-medium">{draft.subject}</div>
      {draft.withdrawn_reason && (
        <p className="m-0 text-13 text-fg-secondary">Withdrawn: {draft.withdrawn_reason}</p>
      )}
      {failed && (
        <p className="m-0 text-13 text-fg-secondary">
          Failed {failed.check}: {failed.reason}
        </p>
      )}
      {folded ? (
        <div className="flex flex-col items-start">
          <p className="m-0 text-14 text-fg-secondary">{preview(draft.text)}</p>
          <Button variant="link" size="link" onClick={() => setFolded(false)}>
            Show full Draft
          </Button>
        </div>
      ) : (
        <EmailBody text={draft.text} />
      )}
    </article>
  )
}

/** A Draft that failed a check, shown in full above its Hand-off. It cannot be approved. */
function FailedDraftCard({ clientName, draft }: { clientName: string; draft: Draft }) {
  const failed = failure(draft)
  return (
    <article
      aria-label="Failed Draft"
      className="flex flex-col gap-3.5 rounded-md border border-danger-line-strong bg-white p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-12 font-medium text-ink">{kindOf(clientName, draft.kind)}</span>
        <Pill tone="red">Cannot be approved</Pill>
      </div>
      {failed && (
        <div role="status" className="flex flex-col gap-1 rounded bg-danger-bg px-3.5 py-3">
          <span className="text-12 font-medium text-danger-fg">
            Failed {failed.check} · kept out of the Approval queue
          </span>
          <span className="text-14 text-danger-deep">{failed.reason}</span>
        </div>
      )}
      <Addressed draft={draft} />
      <EmailBody text={draft.text} className="border-t border-line pt-3.5" />
    </article>
  )
}

/**
 * An open Hand-off, or one a follow-up is owed on: why it came to a person and what an email said
 * about it, and one box with two actions. The first drafts from the text as Guidance; the second
 * closes the Hand-off with the text as its note, after asking. Both need text. A refusal or a
 * model error shows beside the actions, and the text stays.
 */
function HandOffCard({
  thread,
  handOff,
  state,
  failedAbove,
  marked,
}: {
  thread: Thread
  handOff: HandOff
  state: HandOffState
  failedAbove: boolean
  marked: boolean
}) {
  const client = useClient()
  const drafting = useDraftFromHandoff(client)
  const closing = useResolveHandoff(client)
  // After a Draft from Guidance failed, the box holds that Guidance, to change and try again.
  const [text, setText] = useState(handOff.guidance_failure ? (handOff.guidance ?? '') : '')
  const [asking, setAsking] = useState(false)
  const [problem, setProblem] = useState<{ title: string; reason: string }>()
  const id = useId()
  const action = handOffAction(thread, handOff)
  const pill = handOffPill(handOff, state === 'follow-up owed')
  const pending = drafting.isPending || closing.isPending
  const empty = text.trim() === ''

  const draft = () => {
    if (empty || pending) return
    setProblem(undefined)
    drafting.mutate(
      { handoffId: handOff.id, guidance: text },
      {
        onSuccess: ({ draft: written }) => {
          const failed = written.status === 'failed' ? failure(written) : undefined
          if (failed) {
            setProblem({
              title: `The new Draft failed ${failed.check} · the Hand-off stays open`,
              reason: failed.reason,
            })
          }
        },
        onError: (error) =>
          setProblem({ title: 'Nothing was drafted · the Hand-off stays open', reason: error.message }),
      },
    )
  }

  const close = () => {
    setProblem(undefined)
    closing.mutate(
      { handoffId: handOff.id, note: text },
      {
        onError: (error) =>
          setProblem({ title: 'Not closed · the Hand-off stays open', reason: error.message }),
      },
    )
  }

  return (
    <article
      aria-label="Hand-off"
      className="flex flex-col gap-3.5 rounded-md border border-warn-line bg-white p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-12 font-medium text-ink">Hand-off · for you</span>
        <Pill tone={pill.tone}>{pill.label}</Pill>
      </div>
      <h4 className="serif m-0 text-24 font-normal">{handOff.summary}</h4>
      <p className="m-0 text-13 leading-5 text-fg-secondary">
        {handOffExplanation(thread, handOff, { marked, failedAbove })}
      </p>
      <div className="flex flex-col gap-2">
        <label htmlFor={id} className="text-13 text-fg-secondary">
          Your answer, or a note
        </label>
        <textarea
          id={id}
          rows={3}
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder="What to tell them, or what you did about it"
          className="w-full resize-y rounded-md border border-line-input bg-white px-3 py-2.5 text-14 text-fg-body"
        />
      </div>
      <p className="m-0 text-13 text-fg-muted">{action.helper}</p>
      {problem && (
        <div role="alert" className="flex flex-col gap-1 rounded bg-danger-bg px-3.5 py-3">
          <span className="text-12 font-medium text-danger-fg">{problem.title}</span>
          <span className="text-14 text-danger-deep">{problem.reason}</span>
        </div>
      )}
      <div className="flex flex-wrap gap-2.5">
        {action.label && (
          <Button
            variant={action.outlined ? 'outline' : 'default'}
            disabled={empty || pending}
            onClick={draft}
          >
            {drafting.isPending ? 'Drafting…' : action.label}
          </Button>
        )}
        <Button variant="secondary" disabled={empty || pending} onClick={() => setAsking(true)}>
          {closing.isPending ? 'Closing…' : 'Close without an email'}
        </Button>
      </div>
      <ConfirmDialog
        open={asking}
        onOpenChange={setAsking}
        {...closeConfirmation(thread, handOff)}
        onConfirm={close}
      />
    </article>
  )
}

/** A Hand-off answered with Guidance whose Draft waits below: no box until it is decided. */
function AnsweredHandOff({ thread, handOff }: { thread: Thread; handOff: HandOff }) {
  const pill = handOffPill(handOff)
  const answer = thread.drafts
    .map((written) => written.draft)
    .find(
      (draft) =>
        draft.status === 'queued' && draft.guidance.some((given) => given.handoff_id === handOff.id),
    )
  const guidance =
    answer?.guidance.find((given) => given.handoff_id === handOff.id)?.text ?? handOff.guidance
  const when = handOff.guidance_draft?.written_at ?? answer?.written_at
  return (
    <article
      aria-label="Hand-off answered by you"
      className="flex flex-col gap-2.5 rounded-md border border-line bg-white px-5 py-[18px]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-12 font-medium text-ink">Hand-off · answered by you</span>
        <Pill tone={pill.tone}>{pill.label}</Pill>
      </div>
      <div className="text-14 font-medium">{handOff.summary}</div>
      <blockquote className="m-0 border-0 border-l-[3px] border-solid border-warn-dot py-0.5 pl-3">
        <div className="text-12 text-fg-muted">
          Your Guidance{when ? `, ${shortDate(when)}, ${time(when)}` : ''}
        </div>
        <div className="mt-0.5 text-14 text-fg-body">{guidance}</div>
      </blockquote>
      <p className="m-0 text-13 text-fg-muted">
        The Draft below was written from this. Approving it resolves this Hand-off. Rejecting it
        leaves the Hand-off open for another answer.
      </p>
    </article>
  )
}

/** A resolved Hand-off: its summary and what it was closed with. */
function ResolvedHandOff({ handOff }: { handOff: HandOff }) {
  const { line, label, text } = resolvedLines(handOff)
  return (
    <article
      aria-label="Hand-off resolved"
      className="flex flex-col gap-1.5 rounded-md border border-line bg-white px-5 py-3.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-13 text-fg-secondary">{line}</span>
        <Pill>Resolved</Pill>
      </div>
      {text && (
        <p className="m-0 text-13 text-fg-muted">
          {label}: {text}
        </p>
      )}
    </article>
  )
}

/** The Stop a reply caused. A Stop is permanent, so nothing here can be done. */
function StopCard() {
  return (
    <div
      role="status"
      aria-label="Stop"
      className="flex flex-col gap-1 rounded-md border border-danger-line bg-danger-bg px-5 py-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-12 font-medium text-danger-fg">Stop · no reply drafted</span>
        <Pill tone="red">Suppressed</Pill>
      </div>
      <p className="m-0 text-14 text-danger-deep">
        Asked to be removed. The Business is Suppressed: no reply was drafted and nothing further
        will be written to it. A Stop is permanent.
      </p>
    </div>
  )
}
