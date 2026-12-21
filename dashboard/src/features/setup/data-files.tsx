import { type UseMutationResult, useSuspenseQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { Pill } from '@/components/ui/pill'
import type { Schemas } from '@/lib/api/client'
import { longDate, plural } from '@/lib/format'
import {
  clientQueries,
  type InboxFiles,
  useClient,
  useSaveDoNotContactList,
  useSaveFactSheet,
  useSaveInboxDate,
} from '@/lib/queries'
import { cn } from '@/lib/utils'

import { CsvBox } from './csv-box'
import { refusalText, SaveBar } from './edit-in-place'
import { PasteDaysForm } from './paste-days'
import { Section, TABLE, TD, TH } from './section'
import { INBOX_FILES } from './setup'

/**
 * The Client's data files on Setup: the Fact sheet and the do-not-contact list, each replaced whole
 * from its text, and the inbox days, each date's business list, Fact changes and replies. Every
 * save is checked by the API as a run would read it, and refused with the run's message if a run
 * would stop on it.
 */

type InboxFile = Schemas['InboxFile']
type InboxDay = Schemas['InboxDay']
type DataFile = Schemas['DataFile']

/** "8 rows", "1 row", or "Not CSV" for a file that does not read as CSV. */
function rowsLabel(file: DataFile): string {
  return file.rows === null ? 'Not CSV' : plural(file.rows, 'row')
}

/** The Fact sheet file in a box, opened in place by the Fact sheet section's Edit. */
export function FactSheetEditor({ onDone }: { onDone: () => void }) {
  const client = useClient()
  const files = useSuspenseQuery(clientQueries.dataFiles(client)).data
  return (
    <FileEditor
      file="fact-sheet.csv"
      initial={files.fact_sheet?.text ?? 'fact,detail\n'}
      save={useSaveFactSheet(client)}
      note="Saved as the Fact sheet file, word for word. Fact changes in the inbox days are still applied on top of it by date. The next run uses it."
      onDone={onDone}
    />
  )
}

/** The do-not-contact list in a box, opened in place by the Never contact section's Edit. */
export function DoNotContactEditor({ onDone }: { onDone: () => void }) {
  const client = useClient()
  const files = useSuspenseQuery(clientQueries.dataFiles(client)).data
  return (
    <FileEditor
      file="do-not-contact.csv"
      initial={files.do_not_contact_list?.text ?? 'email_domain,added\n'}
      save={useSaveDoNotContactList(client)}
      note="Saved as the do-not-contact list, word for word: one email domain a row, with the date it was added if known. A Stop stays whatever the list says."
      onDone={onDone}
    />
  )
}

function FileEditor({
  file,
  initial,
  save,
  note,
  onDone,
}: {
  file: string
  initial: string
  save: UseMutationResult<void, Error, string>
  note: string
  onDone: () => void
}) {
  const client = useClient()
  const [text, setText] = useState(initial)
  const [refusal, setRefusal] = useState<string>()
  return (
    <div className="flex flex-col gap-3.5 border-t border-line-subtle px-5 py-[18px]">
      <CsvBox file={file} value={text} onChange={setText} />
      <SaveBar
        note={note}
        refusal={refusal}
        pending={save.isPending}
        onCancel={onDone}
        onSave={() => {
          if (save.isPending) return
          setRefusal(undefined)
          save.mutate(text, {
            onSuccess: onDone,
            onError: (error) => setRefusal(refusalText(error, client)),
          })
        }}
      />
    </div>
  )
}

/** Which form is open in the inbox days: adding a date, pasting days, or changing a date not yet
 * run. */
type Open = { kind: 'add' } | { kind: 'paste' } | { kind: 'change'; day: InboxDay } | null

/**
 * Every inbox date with its three files, their rows and whether it has been run. "Paste days"
 * places later days given in the Brief's shape; "Add a date" starts the day after the last; a date
 * not yet run can have each file replaced or removed.
 */
export function InboxDaysSection() {
  const client = useClient()
  const files = useSuspenseQuery(clientQueries.dataFiles(client)).data
  const [open, setOpen] = useState<Open>(null)
  const days = files.inbox_days
  return (
    <Section
      label="Inbox days"
      note={days.length === 0 ? 'No inbox dates yet' : plural(days.length, 'date')}
      action={
        <div className="flex gap-2">
          <Button size="sm" variant="secondary" disabled={open !== null} onClick={() => setOpen({ kind: 'paste' })}>
            Paste days
          </Button>
          <Button size="sm" variant="secondary" disabled={open !== null} onClick={() => setOpen({ kind: 'add' })}>
            Add a date
          </Button>
        </div>
      }
    >
      <p className="-mt-2.5 mb-0 px-5 pb-3.5 text-13 text-fg-muted">
        What arrives on each run date. The simulation runs them in date order, as many as there are.
        A date&rsquo;s files can change until it has been run; after that, Start over first.
      </p>
      <div className="overflow-x-auto border-t border-line-subtle">
        <table className={cn(TABLE, 'min-w-[600px]')}>
          <thead>
            <tr>
              <th scope="col" className={cn(TH, 'w-[20%]')}>
                Date
              </th>
              {INBOX_FILES.map(({ file, heading }) => (
                <th key={file} scope="col" className={cn(TH, 'w-[16%]')}>
                  {heading}
                </th>
              ))}
              <th scope="col" className={cn(TH, 'w-[18%]')}>
                Run
              </th>
              <th scope="col" className={cn(TH, 'w-[14%]')}>
                <span className="sr-only">Change</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {days.length === 0 && (
              <tr>
                <td colSpan={6} className={cn(TD, 'text-fg-muted')}>
                  The Client has no inbox dates. Add one to run.
                </td>
              </tr>
            )}
            {days.map((day) => (
              <tr key={day.run_date}>
                <th scope="row" className={cn(TD, 'font-medium text-ink tabular-nums')}>
                  {longDate(day.run_date)}
                </th>
                {INBOX_FILES.map(({ file }) => {
                  const data = day.files[file]
                  return (
                    <td key={file} className={cn(TD, 'text-fg-secondary tabular-nums')}>
                      {data ? rowsLabel(data) : <span className="text-fg-muted">—</span>}
                    </td>
                  )
                })}
                <td className={TD}>
                  {day.already_run ? <Pill tone="green">Run</Pill> : <Pill>Not run yet</Pill>}
                </td>
                <td className={cn(TD, 'py-0 align-middle')}>
                  {!day.already_run && (
                    <Button
                      variant="link"
                      size="link"
                      disabled={open !== null}
                      onClick={() => setOpen({ kind: 'change', day })}
                    >
                      Change
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {open?.kind === 'paste' && (
        <PasteDaysForm
          startDate={files.new_date}
          taken={days.map((day) => day.run_date)}
          onDone={() => setOpen(null)}
        />
      )}
      {open?.kind === 'add' && (
        <InboxDateForm
          key="add"
          startDate={files.new_date ?? ''}
          taken={days.map((day) => day.run_date)}
          onDone={() => setOpen(null)}
        />
      )}
      {open?.kind === 'change' && (
        <InboxDateForm key={open.day.run_date} day={open.day} onDone={() => setOpen(null)} />
      )}
    </Section>
  )
}

/**
 * One inbox date's three files, each in a box: for a new date ("Add a date"), with the date to
 * set; for a date not yet run, with its files as they are. Each box is saved word for word as its
 * file; an empty box means no file, so emptying one removes it.
 */
function InboxDateForm({
  day,
  startDate = '',
  taken = [],
  onDone,
}: {
  day?: InboxDay
  startDate?: string
  taken?: string[]
  onDone: () => void
}) {
  const client = useClient()
  const save = useSaveInboxDate(client)
  const [runDate, setRunDate] = useState(day?.run_date ?? startDate)
  const [texts, setTexts] = useState<Record<InboxFile, string>>({
    'business list': day?.files['business list']?.text ?? '',
    'fact changes': day?.files['fact changes']?.text ?? '',
    replies: day?.files.replies?.text ?? '',
  })
  const [refusal, setRefusal] = useState<string>()

  const submit = () => {
    if (save.isPending) return
    if (runDate === '') return setRefusal('Give the date the files arrive on')
    if (day === undefined && taken.includes(runDate)) {
      return setRefusal(`${longDate(runDate)} is already an inbox date: change its files in its row`)
    }
    const files: InboxFiles = Object.fromEntries(
      INBOX_FILES.map(({ file }) => [file, texts[file].trim() === '' ? null : texts[file]]),
    )
    setRefusal(undefined)
    save.mutate(
      { runDate, files },
      { onSuccess: onDone, onError: (error) => setRefusal(refusalText(error, client)) },
    )
  }

  return (
    <div className="flex flex-col gap-4 border-t border-line-subtle bg-surface-alt px-5 py-[18px] rounded-b-md">
      <h3 className="m-0 text-13 font-semibold text-ink">
        {day === undefined ? 'Add a date' : `Change ${longDate(day.run_date)}`}
      </h3>
      {day === undefined && (
        <div className="flex flex-col gap-2">
          <label htmlFor="inbox-date" className="text-13 text-fg-secondary">
            Date
          </label>
          <input
            id="inbox-date"
            type="date"
            value={runDate}
            onChange={(event) => setRunDate(event.target.value)}
            className="min-h-11 w-[200px] rounded-md border border-line-input bg-white px-3 text-14 text-fg-body tabular-nums"
          />
        </div>
      )}
      {INBOX_FILES.map(({ file, name, heading }) => (
        <div key={file} className="flex flex-col gap-1.5">
          <h4 className="m-0 text-13 font-medium text-ink">{heading}</h4>
          <CsvBox
            file={name}
            value={texts[file]}
            onChange={(text) => setTexts((was) => ({ ...was, [file]: text }))}
          />
        </div>
      ))}
      <SaveBar
        note="Each box is saved word for word as its file; an empty box means no file. The date is checked as a run of it would read it."
        refusal={refusal}
        pending={save.isPending}
        onCancel={onDone}
        onSave={submit}
      />
    </div>
  )
}
