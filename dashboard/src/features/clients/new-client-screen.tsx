import { useSuspenseQuery } from '@tanstack/react-query'
import { useBlocker, useNavigate } from '@tanstack/react-router'
import { type ReactNode, useCallback, useEffect, useId, useRef, useState } from 'react'

import { Scroll } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { count, dollars } from '@/features/runs/runs'
import { CsvBox } from '@/features/setup/csv-box'
import { DatedFile } from '@/features/setup/dated-file'
import { IdentityForm, RulesForm, SkillForm, WordsForm } from '@/features/setup/forms'
import { Section } from '@/features/setup/section'
import { emptyFile, formatOf, INBOX_FILE_HEADINGS } from '@/features/setup/setup'
import type { Schemas } from '@/lib/api/client'
import { plural } from '@/lib/format'
import {
  CreateRefusedError,
  formatsQuery,
  useCheckClient,
  useCreateClient,
  useProposeSetup,
  useReviewBrief,
} from '@/lib/queries'

import {
  factNamesOf,
  folderOf,
  type InboxFile,
  newClientOf,
  type NewClientPart,
  type NewClientProblem,
  type Reading,
  type Review,
  type ReviewInboxFile,
  reviewOf,
} from './new-client'

/** How long after the last change the review is checked again. */
const CHECK_AFTER_MS = 400

/**
 * New Client, in two steps. First the Brief, pasted whole into one box: "Read brief" asks the API
 * for the review with the Brief reader's (Claude's) proposal of the rules, identity and Skill, or
 * the person starts without one. Then the review: every part of the new Client in the forms Setup
 * uses, filled from the proposal, with what reading the Brief cost or why there is no proposal;
 * each day's file with its date; what the Brief held that could not be placed; and what to
 * notice. Every part is checked by the API as Create checks it, a moment after each change, and
 * each message shows beside the part it comes from. Nothing is written until Create, which makes
 * the Client's folder and opens its Setup screen; a refused Create shows why beside each part and
 * keeps everything as typed.
 */
export function NewClientScreen() {
  const [brief, setBrief] = useState('')
  const [started, setStarted] = useState<{ review: Review; problems: NewClientProblem[] } | null>(null)
  return (
    <Scroll>
      <div className="flex flex-col gap-6 px-9 pt-8 pb-10">
        {started === null ? (
          <BriefStep brief={brief} onBrief={setBrief} onRead={(review, problems) => setStarted({ review, problems })} />
        ) : (
          <ReviewStep
            review={started.review}
            problems={started.problems}
            onChange={(review) => setStarted({ ...started, review })}
            onBack={() => setStarted(null)}
          />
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
  onRead: (review: Review, problems: NewClientProblem[]) => void
}) {
  const id = useId()
  const byCode = useReviewBrief()
  const propose = useProposeSetup()
  const opened = (given: Schemas['NewClientReview'], failure: string | null = null) =>
    onRead(reviewOf(given, failure), given.problems)
  // The data is split by code; the Brief reader proposes the rest. Without a proposal, the
  // review still opens with the data, and says why.
  const read = () =>
    propose.mutate(brief, {
      onSuccess: (proposed) => opened(proposed),
      onError: (error) => byCode.mutate(brief, { onSuccess: (given) => opened(given, error.message) }),
    })
  const pending = byCode.isPending || propose.isPending
  return (
    <>
      <Heading>
        Paste the business&rsquo;s brief whole: its rules as prose and its data as CSV blocks under
        headings naming each day. Code copies each block word for word, and Claude proposes the
        rules, identity and Skill; you check every part before anything is written.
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
          {byCode.error && (
            <div role="alert" className="rounded bg-danger-bg px-3.5 py-3 text-14 text-danger-deep">
              {byCode.error.message}
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-3">
            <p role="status" className="m-0 flex-[1_1_260px] text-13 text-fg-muted">
              {propose.isPending
                ? 'Claude is reading the brief and proposing the rules, identity and Skill. This can take a minute.'
                : 'Each CSV block is found by its header row; each day’s date comes from the brief where it names one. Any file can be pasted or uploaded on its own in the next step.'}
            </p>
            <div className="flex gap-2.5">
              <Button
                variant="secondary"
                disabled={pending}
                onClick={() => byCode.mutate('', { onSuccess: (given) => opened(given) })}
              >
                Start without a brief
              </Button>
              <Button disabled={brief.trim() === '' || pending} onClick={read}>
                {pending ? 'Reading…' : 'Read brief'}
              </Button>
            </div>
          </div>
        </div>
      </Section>
    </>
  )
}

// --- Step two: the review -----------------------------------------------------------------

/** A message from checking the review, beside the part it is about. An inbox file's is kept by
 * its key, so it stays with the file while others are added or removed. */
interface Shown {
  part: NewClientPart
  cause: string
  file: string | null
  key: number | null
}

function ReviewStep({
  review,
  problems,
  onChange,
  onBack,
}: {
  review: Review
  /** Every part that fails as the review opens, as the API checked it. */
  problems: NewClientProblem[]
  onChange: (review: Review) => void
  onBack: () => void
}) {
  const navigate = useNavigate()
  const formats = useSuspenseQuery(formatsQuery).data
  const create = useCreateClient()
  const check = useCheckClient().mutate
  // A proposal's failing parts show beside each from the start, as a refused Create's would.
  const [shown, setShown] = useState<Shown[]>(() => shownOf(problems, review.inbox))
  const [refusal, setRefusal] = useState<string>()
  // Each change is checked as Create checks it, a moment after the last; only the latest check's
  // answer is shown, so a message never outlives the change that fixed it.
  const changed = useRef(false)
  const checks = useRef(0)
  useEffect(() => {
    if (!changed.current) return
    const at = ++checks.current
    const timer = setTimeout(() => {
      const inbox = review.inbox
      check(newClientOf(review), {
        onSuccess: (found) => {
          if (at === checks.current) setShown(shownOf(found, inbox))
        },
      })
    }, CHECK_AFTER_MS)
    return () => clearTimeout(timer)
  }, [review, check])
  const [askingBack, setAskingBack] = useState(false)
  const created = useRef(false)
  const shouldBlock = useCallback(() => !created.current, [])
  const leaving = useBlocker({ shouldBlockFn: shouldBlock, enableBeforeUnload: shouldBlock, withResolver: true })

  /** Change part of the review; that part's messages are out of date, so they go until the
   * check after the change says what still fails. */
  const change = (part: NewClientPart, edit: Partial<Review>, key?: number) => {
    changed.current = true
    onChange({ ...review, ...edit })
    setShown((was) => was.filter((each) => each.part !== part || (key !== undefined && each.key !== key)))
  }
  const of = (part: NewClientPart) => shown.filter((each) => each.part === part)
  const folder = folderOf(review)

  const submit = () => {
    if (create.isPending) return
    // Create checks every part exactly as the check does; a check still on its way is dropped.
    checks.current++
    setRefusal(undefined)
    const sent = review.inbox
    create.mutate(newClientOf(review), {
      onSuccess: (listed) => {
        created.current = true
        void navigate({ to: '/clients/$client/setup', params: { client: listed.client } })
      },
      onError: (error) => {
        setRefusal(error.message)
        setShown(error instanceof CreateRefusedError ? shownOf(error.problems, sent) : [])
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
      {review.reading !== null && <BriefReader reading={review.reading} failing={new Set(shown.map((each) => each.part)).size} />}
      {review.notices.length > 0 && <Notices notices={review.notices} />}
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
          <Section label="Fact sheet" note={`Saved as ${formatOf(formats, 'fact sheet').name}`}>
            <div className="flex flex-col gap-3.5 px-5 pb-5">
              <p className="m-0 text-13 text-fg-muted">The only source of answers, word for word.</p>
              <Problems shown={of('fact sheet')} />
              <CsvBox
                file={formatOf(formats, 'fact sheet').name}
                value={review.factSheet}
                onChange={(factSheet) => change('fact sheet', { factSheet })}
              />
            </div>
          </Section>
          <Section label="Do-not-contact list" note={`Saved as ${formatOf(formats, 'do-not-contact list').name}`}>
            <div className="flex flex-col gap-3.5 px-5 pb-5">
              <p className="m-0 text-13 text-fg-muted">
                Businesses never to contact, by email domain, with the date each was added if known.
              </p>
              <Problems shown={of('do-not-contact list')} />
              <CsvBox
                file={formatOf(formats, 'do-not-contact list').name}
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

/** Each problem beside its part; an inbox file's by the key of the file it was found in, among
 * the inbox files `inbox` lists in the order checked. */
function shownOf(problems: NewClientProblem[], inbox: ReviewInboxFile[]): Shown[] {
  return problems.map((problem) => ({
    part: problem.part,
    cause: problem.cause,
    file: problem.file ?? null,
    key: problem.inbox_file == null ? null : (inbox[problem.inbox_file]?.key ?? null),
  }))
}

/**
 * What the Brief reader made of the Brief, over the review: that Claude proposed the rules,
 * identity and Skill, with the model, tokens and cost of reading it; or why it could not, with
 * the forms left empty to fill in.
 */
function BriefReader({ reading, failing }: { reading: Reading; failing: number }) {
  if ('failure' in reading) {
    return (
      <section aria-label="Brief reader">
        <div
          role="alert"
          className="flex flex-col gap-1.5 rounded-md border border-warn-line-soft bg-warn-bg px-5 py-[18px] text-warn-deep"
        >
          <div className="serif text-24">Claude could not propose the setup</div>
          <p className="m-0 text-13 leading-5 [overflow-wrap:anywhere]">{reading.failure}</p>
          <p className="m-0 text-13 leading-5">
            The brief&rsquo;s data is below as it was split. Fill in the rules, identity and Skill
            by hand, or go back and read the brief again.
          </p>
        </div>
      </section>
    )
  }
  const { usage } = reading
  const chips = [
    usage.model,
    `${count(usage.input_tokens)} tokens in · ${count(usage.output_tokens)} out`,
    dollars(usage.cost_usd),
  ]
  return (
    <section
      aria-label="Brief reader"
      className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 rounded-md border border-line bg-surface-alt px-5 py-[18px]"
    >
      <div className="min-w-0 flex-[1_1_420px]">
        <div className="serif text-24 text-ink">Proposed by Claude</div>
        <p className="mt-1.5 mb-0 text-13 leading-5 text-fg-secondary">
          The rules, identity and Skill below are the Brief reader&rsquo;s proposal from the brief:
          check each before Create. The data is the brief&rsquo;s own, copied word for word by code.
          {failing > 0 && ` ${plural(failing, 'part')} would stop a run: see why beside ${failing === 1 ? 'it' : 'each'}.`}
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        {chips.map((chip) => (
          <span
            key={chip}
            className="rounded border border-line bg-white px-2.5 py-1.5 font-mono text-12 [overflow-wrap:anywhere] text-fg-body"
          >
            {chip}
          </span>
        ))}
      </div>
    </section>
  )
}

/** What to notice about how the Brief was read, such as that it holds no do-not-contact list. */
function Notices({ notices }: { notices: string[] }) {
  return (
    <section
      aria-label="Notices"
      role="status"
      className="flex flex-col gap-1 rounded-md border border-warn-line-soft bg-warn-bg px-5 py-3.5 text-13 leading-5 text-warn-deep"
    >
      {notices.map((notice) => (
        <p key={notice} className="m-0">
          {notice}
        </p>
      ))}
    </section>
  )
}

/** The messages for one part, beside it. */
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
  const formats = useSuspenseQuery(formatsQuery).data
  const [adding, setAdding] = useState<InboxFile>(formats.inbox_files[0]!)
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
              {formats.inbox_files.map((file) => (
                <option key={file} value={file}>
                  {INBOX_FILE_HEADINGS[file]}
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
                  text: emptyFile(formats, adding),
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
  const formats = useSuspenseQuery(formatsQuery).data
  const heading = INBOX_FILE_HEADINGS[given.file]
  const { name } = formatOf(formats, given.file)
  const day = given.from?.day ?? null
  return (
    <DatedFile
      label={day === null ? heading : `${heading}, Day ${day}`}
      source={given.from === null ? 'Added here' : (given.from.heading ?? 'From the brief')}
      runDate={given.runDate}
      onRunDate={(runDate) => onChange({ runDate })}
      missingDate={
        day === null
          ? 'Give the date it arrives on'
          : `The brief gives no date for Day ${day}: give the date it arrives on`
      }
      file={name}
      text={given.text}
      onText={(text) => onChange({ text })}
      onRemove={onRemove}
    >
      <Problems shown={shown} />
    </DatedFile>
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
            <pre className="relative m-0 overflow-x-auto rounded border border-line-subtle bg-page px-3 py-2.5 font-mono text-12 leading-5 text-fg-body">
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
