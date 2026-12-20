import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useEffect, useState } from 'react'

import { Scroll } from '@/components/layout'
import { Button, Kbd } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Pill } from '@/components/ui/pill'
import { shortDate, time } from '@/lib/format'
import { clientQueries, useApprove, useClient, useEdit, useReject } from '@/lib/queries'

import {
  businessDetails,
  type Decided,
  type Draft,
  draftConfirmation,
  draftLines,
  draftStatus,
  editableParts,
  type Message,
  paragraphs,
  preview,
  prospectLines,
  shownDraft,
  type Thread,
  type ThreadDraft,
  threadAddress,
  timeline,
} from './thread'

/** One Thread: its messages in order under date markers, then its Draft, and beside them the
 * Business and how the Draft was made. */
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
  const items = timeline(thread, shown)
  const latestEmail = thread.messages.findLast((message) => message.kind === 'email')
  const aboutEmail =
    shown === undefined && latestEmail
      ? thread.drafts.find((written) => written.draft.id === latestEmail.draft_id)
      : undefined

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
            {items.map((item) => {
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
                      first={item.first}
                      folded={item.folded}
                    />
                  )
                case 'draft':
                  return (
                    <DraftCard
                      key={item.key}
                      clientName={clientName}
                      written={item.written}
                      first={item.first}
                      decided={decided.get(item.written.draft.id)}
                      onDecided={onDecided}
                    />
                  )
              }
            })}
            {shown === undefined && (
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
          />
        </Scroll>
      </div>
    </Scroll>
  )
}

/** An email the Client approved, or a reply the Business sent, which has no subject. */
function EmailCard({
  clientName,
  businessName,
  message,
  first,
  folded: foldedAtFirst,
}: {
  clientName: string
  businessName: string
  message: Message
  first: boolean
  folded: boolean
}) {
  const [folded, setFolded] = useState(foldedAtFirst)
  const received = message.kind === 'reply'
  const when = `${shortDate(message.at)}, ${time(message.at)}`
  return (
    <article className="rounded-md border border-line bg-white px-5 py-[18px]">
      <div className="flex flex-wrap justify-between gap-2 text-12 font-medium">
        <span className="text-ink">
          {received
            ? `${businessName} · reply received`
            : `${clientName} · ${first ? 'first email' : 'reply'}`}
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
        <EmailBody text={message.text} className="mt-2.5" />
      )}
    </article>
  )
}

function EmailBody({ text, className = '' }: { text: string; className?: string }) {
  return (
    <div className={`flex flex-col gap-2.5 text-14 text-fg-body ${className}`}>
      {paragraphs(text).map((block, index) => (
        <p key={index} className={block.unsubscribe ? 'm-0 text-13 text-fg-muted' : 'm-0'}>
          {block.lines.map((line, at) => (
            <span key={at}>
              {at > 0 && <br />}
              {line}
            </span>
          ))}
        </p>
      ))}
    </div>
  )
}

function DraftCard({
  clientName,
  written,
  first,
  decided,
  onDecided,
}: {
  clientName: string
  written: ThreadDraft
  first: boolean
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
        <span className="text-12 font-medium text-ink">
          {clientName} · {first ? 'first email' : 'draft reply'}
        </span>
        <Pill tone={pill.tone}>{pill.label}</Pill>
      </div>
      <dl className="m-0 grid grid-cols-[60px_1fr] gap-x-3 gap-y-1.5 text-13">
        <dt className="text-fg-muted">To</dt>
        <dd className="m-0 font-mono text-12 leading-[18px]">{draft.recipient}</dd>
        <dt className="text-fg-muted">Subject</dt>
        <dd className="m-0 font-medium">{draft.subject}</dd>
      </dl>
      {waiting && editing ? (
        // The editor has its own Save and Cancel in place of the actions below.
        <DraftEditor draft={draft} onDone={() => setEditing(false)} />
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
                {...draftConfirmation(asking ?? 'approved', draft, first)}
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
function DraftEditor({ draft, onDone }: { draft: Draft; onDone: () => void }) {
  const client = useClient()
  const edit = useEdit(client)
  const parts = editableParts(draft.text)
  const [body, setBody] = useState(parts.body)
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
        {parts.unsubscribe && <p className="m-0 text-13 text-fg-muted">{parts.unsubscribe}</p>}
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
}: {
  thread: Thread
  written: ThreadDraft | undefined
  heading: string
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
