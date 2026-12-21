import { useBlocker, useNavigate } from '@tanstack/react-router'
import { type ReactNode, useCallback, useId, useRef, useState } from 'react'

import { Scroll } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Pill } from '@/components/ui/pill'
import { CsvBox } from '@/features/setup/csv-box'
import { INBOX_FILES } from '@/features/setup/data-files'
import { IdentityForm, RulesForm, SkillForm, WordsForm } from '@/features/setup/forms'
import { Section } from '@/features/setup/section'
import { plural } from '@/lib/format'
import { CreateRefusedError, useCreateClient, useSplitBrief } from '@/lib/queries'
import { cn } from '@/lib/utils'

import {
  factNamesOf,
  folderOf,
  type InboxFile,
  newClientOf,
  type NewClientPart,
  type Review,
  type ReviewInboxFile,
  reviewFrom,
} from './new-client'

/**
 * New Client, in two steps. First the Brief, pasted whole into one box: "Read brief" splits it,
 * or the person starts without one. Then the review: every part of the new Client in the forms
 * Setup uses, each day's file with its date, and what the Brief held that could not be placed.
 * Nothing is written until Create, which makes the Client's folder and opens its Setup screen; a
 * refused Create shows why beside each part and keeps everything as typed.
 */
export function NewClientScreen() {
  const [brief, setBrief] = useState('')
  const [review, setReview] = useState<Review | null>(null)
  return (
    <Scroll>
      <div className="flex flex-col gap-6 px-9 pt-8 pb-10">
        {review === null ? (
          <BriefStep brief={brief} onBrief={setBrief} onRead={setReview} />
        ) : (
          <ReviewStep review={review} onChange={setReview} onBack={() => setReview(null)} />
        )}
      </div>
    </Scroll>
  )
}

function Heading({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0 flex-[1_1_480px]">
        <h1 className="serif m-0 text-34">New Client</h1>
        <p className="mt-1.5 mb-0 max-w-[720px] text-14 text-fg-secondary">{children}</p>
      </div>
      {action}
    </div>
  )
}

// --- Step one: the Brief ------------------------------------------------------------------

function BriefStep({
  brief,
  onBrief,
  onRead,
}: {
  brief: string
  onBrief: (brief: string) => void
  onRead: (review: Review) => void
}) {
  const id = useId()
  const split = useSplitBrief()
  const read = () =>
    split.mutate({ text: brief }, { onSuccess: (found) => onRead(reviewFrom(found)) })
  return (
    <>
      <Heading>
        Paste the business&rsquo;s brief whole: its rules as prose and its data as CSV blocks under
        headings naming each day. Code copies each block word for word; you check every part before
        anything is written.
      </Heading>
      <Section label="Brief" note="Nothing is saved from here">
        <div className="flex flex-col gap-3.5 px-5 pb-5">
          <label htmlFor={id} className="sr-only">
            Brief
          </label>
          <textarea
            id={id}
            value={brief}
            spellCheck={false}
            rows={18}
            placeholder={'The business, its rules, then its data:\n\nDAY 1 NEW BUSINESSES\nid,name,email,…'}
            onChange={(event) => onBrief(event.target.value)}
            className="w-full resize-y rounded-md border border-line-input bg-white px-3 py-2.5 font-mono text-12 leading-5 text-fg-body placeholder:text-fg-muted"
          />
          {split.error && (
            <div role="alert" className="rounded bg-danger-bg px-3.5 py-3 text-14 text-danger-deep">
              {split.error.message}
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-3">
            <p className="m-0 flex-[1_1_260px] text-13 text-fg-muted">
              Each CSV block is found by its header row; each day&rsquo;s date comes from the brief
              where it names one. Any file can be pasted or uploaded on its own in the next step.
            </p>
            <div className="flex gap-2.5">
              <Button variant="secondary" onClick={() => onRead(reviewFrom(null))}>
                Start without a brief
              </Button>
              <Button disabled={brief.trim() === '' || split.isPending} onClick={read}>
                {split.isPending ? 'Reading…' : 'Read brief'}
              </Button>
            </div>
          </div>
        </div>
      </Section>
    </>
  )
}

// --- Step two: the review -----------------------------------------------------------------

/** A refused Create's message, beside the part it is about. An inbox file's is kept by its key,
 * so it stays with the file while others are added or removed. */
interface Shown {
  part: NewClientPart
  cause: string
  file: string | null
  key: number | null
}

function ReviewStep({
  review,
  onChange,
  onBack,
}: {
  review: Review
  onChange: (review: Review) => void
  onBack: () => void
}) {
  const navigate = useNavigate()
  const create = useCreateClient()
  const [shown, setShown] = useState<Shown[]>([])
  const [refusal, setRefusal] = useState<string>()
  const [askingBack, setAskingBack] = useState(false)
  const created = useRef(false)
  const shouldBlock = useCallback(() => !created.current, [])
  const leaving = useBlocker({ shouldBlockFn: shouldBlock, enableBeforeUnload: shouldBlock, withResolver: true })

  /** Change part of the review; that part's messages are out of date, so they go. */
  const change = (part: NewClientPart, changed: Partial<Review>, key?: number) => {
    onChange({ ...review, ...changed })
    setShown((was) => was.filter((each) => each.part !== part || (key !== undefined && each.key !== key)))
  }
  const of = (part: NewClientPart, key?: number) =>
    shown.filter((each) => each.part === part && (key === undefined || each.key === key))
  const folder = folderOf(review)

  const submit = () => {
    if (create.isPending) return
    setRefusal(undefined)
    const sent = review.inbox
    create.mutate(newClientOf(review), {
      onSuccess: (listed) => {
        created.current = true
        void navigate({ to: '/clients/$client/setup', params: { client: listed.client } })
      },
      onError: (error) => {
        setRefusal(error.message)
        setShown(
          error instanceof CreateRefusedError
            ? error.problems.map((problem) => ({
                part: problem.part,
                cause: problem.cause,
                file: problem.file ?? null,
                key: problem.inbox_file == null ? null : (sent[problem.inbox_file]?.key ?? null),
              }))
            : [],
        )
      },
    })
  }

  const setInboxFile = (key: number, changed: Partial<ReviewInboxFile>) =>
    change(
      'inbox',
      { inbox: review.inbox.map((given) => (given.key === key ? { ...given, ...changed } : given)) },
      key,
    )

  return (
    <>
      <Heading
        action={
          <Button variant="secondary" onClick={() => setAskingBack(true)}>
            Back to the brief
          </Button>
        }
      >
        Check every part of the new Client, and change anything here. Nothing is written until
        Create, which checks each part as a run reads its file.
      </Heading>
      <div className="flex flex-wrap items-start gap-6">
        <div className="flex min-w-0 flex-[3_1_520px] flex-col gap-6">
          <Section label="Rules" note="Saved as the rules file">
            <div className="flex flex-col gap-5 px-5 pb-5">
              <Problems shown={of('rules')} />
              <RulesForm
                value={review.rules}
                onChange={(rules) => change('rules', { rules })}
                factNames={factNamesOf(review.factSheet)}
              />
            </div>
          </Section>
          <Section label="Fact sheet" note="Saved as fact-sheet.csv">
            <div className="flex flex-col gap-3.5 px-5 pb-5">
              <p className="m-0 text-13 text-fg-muted">The only source of answers, word for word.</p>
              <Problems shown={of('fact sheet')} />
              <CsvBox file="fact-sheet.csv" value={review.factSheet} onChange={(factSheet) => change('fact sheet', { factSheet })} />
            </div>
          </Section>
          <Section label="Do-not-contact list" note="Saved as do-not-contact.csv">
            <div className="flex flex-col gap-3.5 px-5 pb-5">
              <p className="m-0 text-13 text-fg-muted">
                Businesses never to contact, by email domain, with the date each was added if known.
              </p>
              <Problems shown={of('do-not-contact list')} />
              <CsvBox
                file="do-not-contact.csv"
                value={review.doNotContactList}
                onChange={(doNotContactList) => change('do-not-contact list', { doNotContactList })}
              />
            </div>
          </Section>
          <InboxSection
            inbox={review.inbox}
            shown={shown}
            onFile={setInboxFile}
            onFiles={(inbox) => change('inbox', { inbox })}
          />
          {review.unplaced.length > 0 && <UnplacedSection unplaced={review.unplaced} />}
        </div>
        <div className="flex min-w-0 flex-[2_1_340px] flex-col gap-6">
          <Section label="Identity" note="Saved as the identity file">
            <div className="flex flex-col gap-3.5 px-5 pb-5">
              <Problems shown={of('identity')} />
              <IdentityForm value={review.identity} onChange={(identity) => change('identity', { identity })} />
            </div>
          </Section>
          <Section label="Skill" note="SKILL.md" mono>
            <div className="flex flex-col gap-3.5 px-5 pb-5">
              <Problems shown={of('skill')} />
              <SkillForm value={review.skill} onChange={(skill) => change('skill', { skill })} />
            </div>
          </Section>
          <Section label="Words and topics" note="Saved in the rules file">
            <div className="flex flex-col gap-3.5 px-5 pb-5">
              <WordsForm value={review.rules} onChange={(rules) => change('rules', { rules })} />
            </div>
          </Section>
        </div>
      </div>
      <CreateBar
        folder={folder}
        onFolder={(typed) => change('folder', { folder: typed })}
        shown={of('folder')}
        refusal={refusal}
        pending={create.isPending}
        onCreate={submit}
      />
      <ConfirmDialog
        open={askingBack || leaving.status === 'blocked'}
        onOpenChange={(open) => {
          if (open) return
          setAskingBack(false)
          leaving.reset?.()
        }}
        title="Leave without creating the Client?"
        description="Nothing has been written. The review and every change made in it are dropped."
        confirmLabel="Leave"
        onConfirm={() => {
          if (leaving.status === 'blocked') leaving.proceed()
          else onBack()
        }}
      />
    </>
  )
}

/** A refused Create's messages for one part, beside it. */
function Problems({ shown }: { shown: Shown[] }) {
  if (shown.length === 0) return null
  return (
    <div role="alert" className="flex flex-col gap-1 rounded bg-danger-bg px-3.5 py-3">
      <span className="text-12 font-medium text-danger-fg">A run would stop on this</span>
      {shown.map((each, at) => (
        <span key={at} className="text-14 [overflow-wrap:anywhere] text-danger-deep">
          {each.file && <span className="font-mono text-12">{each.file}: </span>}
          {each.cause}
        </span>
      ))}
    </div>
  )
}

/** The header an added file starts with, where every Client's is the same. */
const STARTS_WITH: Record<InboxFile, string> = {
  'business list': '',
  'fact changes': 'fact,new detail\n',
  replies: 'thread,received_at,message\n',
}

function InboxSection({
  inbox,
  shown,
  onFile,
  onFiles,
}: {
  inbox: ReviewInboxFile[]
  shown: Shown[]
  onFile: (key: number, changed: Partial<ReviewInboxFile>) => void
  onFiles: (inbox: ReviewInboxFile[]) => void
}) {
  const kindId = useId()
  const [adding, setAdding] = useState<InboxFile>('business list')
  const dates = new Set(inbox.map((given) => given.runDate).filter(Boolean))
  const loose = shown.filter((each) => each.part === 'inbox' && each.key === null)
  return (
    <Section label="Inbox days" note={dates.size === 0 ? 'No dates yet' : plural(dates.size, 'date')}>
      <div className="flex flex-col gap-3.5 px-5 pb-5">
        <p className="m-0 text-13 text-fg-muted">
          What arrives on each run date, each file saved word for word in that date&rsquo;s inbox
          folder. A date holds one business list, one Fact changes file and one replies file.
        </p>
        <Problems shown={loose} />
        {inbox.length === 0 && <p className="m-0 text-13 text-fg-muted">No inbox files yet.</p>}
        {inbox.map((given) => (
          <InboxFileCard
            key={given.key}
            given={given}
            shown={shown.filter((each) => each.part === 'inbox' && each.key === given.key)}
            onChange={(changed) => onFile(given.key, changed)}
            onRemove={() => onFiles(inbox.filter((each) => each.key !== given.key))}
          />
        ))}
        <div className="flex flex-wrap items-end gap-2.5">
          <div className="flex flex-col gap-1.5">
            <label htmlFor={kindId} className="text-12 font-medium text-fg-secondary">
              File to add
            </label>
            <select
              id={kindId}
              value={adding}
              onChange={(event) => setAdding(event.target.value as InboxFile)}
              className="min-h-9 rounded-md border border-line-input bg-white px-3 pr-8 text-14 text-fg-body"
            >
              {INBOX_FILES.map(({ file, heading }) => (
                <option key={file} value={file}>
                  {heading}
                </option>
              ))}
            </select>
          </div>
          <Button
            size="sm"
            variant="secondary"
            onClick={() =>
              onFiles([
                ...inbox,
                {
                  key: Math.max(-1, ...inbox.map((each) => each.key)) + 1,
                  file: adding,
                  runDate: '',
                  text: STARTS_WITH[adding],
                  from: null,
                },
              ])
            }
          >
            Add a file
          </Button>
        </div>
      </div>
    </Section>
  )
}

function InboxFileCard({
  given,
  shown,
  onChange,
  onRemove,
}: {
  given: ReviewInboxFile
  shown: Shown[]
  onChange: (changed: Partial<ReviewInboxFile>) => void
  onRemove: () => void
}) {
  const dateId = useId()
  const { heading, name } = INBOX_FILES.find((each) => each.file === given.file)!
  const day = given.from?.day ?? null
  const label = day === null ? heading : `${heading}, Day ${day}`
  return (
    <div role="group" aria-label={label} className="flex flex-col gap-3 rounded-md border border-line px-4 py-3.5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-0.5">
          <h3 className="m-0 text-13 font-semibold text-ink">{label}</h3>
          <span className={cn('text-12 text-fg-muted', given.from?.heading && 'font-mono')}>
            {given.from === null ? 'Added here' : (given.from.heading ?? 'From the brief')}
          </span>
        </div>
        <div className="flex items-end gap-2.5">
          <div className="flex flex-col gap-1.5">
            <label htmlFor={dateId} className="text-12 font-medium text-fg-secondary">
              Date
            </label>
            <input
              id={dateId}
              type="date"
              value={given.runDate}
              onChange={(event) => onChange({ runDate: event.target.value })}
              className="min-h-9 w-[180px] rounded-md border border-line-input bg-white px-3 text-14 text-fg-body tabular-nums"
            />
          </div>
          <Button variant="secondary" size="sm" aria-label={`Remove ${label}`} onClick={onRemove}>
            Remove
          </Button>
        </div>
      </div>
      {given.runDate === '' && (
        <Pill tone="amber" className="self-start whitespace-normal">
          {day === null
            ? 'Give the date it arrives on'
            : `The brief gives no date for Day ${day}: give the date it arrives on`}
        </Pill>
      )}
      <Problems shown={shown} />
      <CsvBox file={name} value={given.text} onChange={(text) => onChange({ text })} />
    </div>
  )
}

function UnplacedSection({ unplaced }: { unplaced: Review['unplaced'] }) {
  return (
    <Section label="Not placed" note={plural(unplaced.length, 'block')}>
      <div className="flex flex-col gap-3.5 px-5 pb-5">
        <p className="m-0 text-13 text-fg-muted">
          Data in the brief that is none of a Client&rsquo;s files. It is not saved; paste it into a
          file above if it belongs in one.
        </p>
        {unplaced.map((text) => (
          <div key={text.line} className="flex flex-col gap-1.5">
            <span className="text-12 text-fg-muted">
              From line {text.line}: {text.reason}
            </span>
            <pre className="m-0 overflow-x-auto rounded border border-line-subtle bg-page px-3 py-2.5 font-mono text-12 leading-5 text-fg-body">
              {text.text}
            </pre>
          </div>
        ))}
      </div>
    </Section>
  )
}

function CreateBar({
  folder,
  onFolder,
  shown,
  refusal,
  pending,
  onCreate,
}: {
  folder: string
  onFolder: (folder: string) => void
  shown: Shown[]
  refusal: string | undefined
  pending: boolean
  onCreate: () => void
}) {
  const id = useId()
  return (
    <section aria-label="Create" className="flex flex-col gap-3.5 rounded-md border border-line bg-surface-alt px-5 py-[18px]">
      {refusal !== undefined && (
        <div role="alert" className="flex flex-col gap-1 rounded bg-danger-bg px-3.5 py-3">
          <span className="text-12 font-medium text-danger-fg">Not created · nothing was written</span>
          <span className="text-14 [overflow-wrap:anywhere] text-danger-deep">{refusal}</span>
        </div>
      )}
      <div className="flex flex-wrap items-end justify-between gap-x-5 gap-y-3">
        <div className="flex min-w-0 flex-[1_1_320px] flex-col gap-1.5">
          <label htmlFor={id} className="text-12 font-medium text-fg-secondary">
            Folder
          </label>
          <input
            id={id}
            value={folder}
            spellCheck={false}
            onChange={(event) => onFolder(event.target.value)}
            className="w-full max-w-[360px] rounded-md border border-line-input bg-white px-3 py-2 font-mono text-13 text-fg-body"
          />
          <p className="m-0 text-12 text-fg-muted">
            The Client&rsquo;s folder in the clients folder: lower-case letters, digits and hyphens,
            and new. It follows the name until you change it.
          </p>
          <Problems shown={shown} />
        </div>
        <Button disabled={pending} onClick={onCreate}>
          {pending ? 'Creating…' : 'Create'}
        </Button>
      </div>
    </section>
  )
}
