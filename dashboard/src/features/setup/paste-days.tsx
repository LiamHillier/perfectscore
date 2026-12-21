import { useId, useState } from 'react'

import { Button } from '@/components/ui/button'
import type { Schemas } from '@/lib/api/client'
import { longDate, plural } from '@/lib/format'
import { type InboxFiles, useClient, useSaveInboxDate, useSplitBrief } from '@/lib/queries'

import { DatedFile } from './dated-file'
import { refusalText, SaveBar } from './edit-in-place'
import { INBOX_FILES } from './setup'

/**
 * Paste days: later days' data in the Brief's shape ("DAY 3 NEW BUSINESSES" and its CSV, "DAY 3
 * REPLIES" and its CSV), placed by the same splitter as a whole Brief. A day the fragment gives no
 * date for starts the day after the Client's last inbox date. The person confirms or changes each
 * file's date, then each date is saved as its own inbox date. A Fact sheet or do-not-contact list
 * in the fragment is listed, not saved: each is replaced in its own section.
 */

type InboxFile = Schemas['InboxFile']

/** A file of the fragment, placed on a date. */
interface Placed {
  key: number
  file: InboxFile
  runDate: string
  text: string
  day: number | null
  heading: string | null
}

/** What the fragment held that is not saved from here. */
interface Placing {
  files: Placed[]
  notSaved: { line: number; why: string }[]
}

export function PasteDaysForm({
  startDate,
  taken,
  onDone,
}: {
  /** The day after the Client's last inbox date, where an undated day starts. */
  startDate: string | null
  /** Every inbox date the Client has. */
  taken: string[]
  onDone: () => void
}) {
  const id = useId()
  const client = useClient()
  const split = useSplitBrief()
  const save = useSaveInboxDate(client)
  const [text, setText] = useState('')
  const [placing, setPlacing] = useState<Placing | null>(null)
  const [refusal, setRefusal] = useState<string>()
  const [saving, setSaving] = useState(false)

  const place = () => {
    setRefusal(undefined)
    split.mutate(
      { text, undated_from: startDate },
      {
        onSuccess: (found) => setPlacing(placingOf(found)),
        onError: (error) => setRefusal(error.message),
      },
    )
  }

  const saveEach = async (files: Placed[]) => {
    const days = daysToSave(files, taken)
    if ('refusal' in days) return setRefusal(days.refusal)
    setRefusal(undefined)
    setSaving(true)
    let left = files
    try {
      for (const [runDate, saved] of days.days) {
        try {
          await save.mutateAsync({ runDate, files: saved })
        } catch (error) {
          setRefusal(`${longDate(runDate)}: ${refusalText(error as Error, client)}`)
          return
        }
        left = left.filter((placed) => placed.runDate !== runDate)
        setPlacing((was) => was && { ...was, files: left })
      }
      onDone()
    } finally {
      setSaving(false)
    }
  }

  const setFile = (key: number, changed: Partial<Placed>) =>
    setPlacing(
      (was) => was && { ...was, files: was.files.map((placed) => (placed.key === key ? { ...placed, ...changed } : placed)) },
    )

  return (
    <div className="flex flex-col gap-4 rounded-b-md border-t border-line-subtle bg-surface-alt px-5 py-[18px]">
      <h3 className="m-0 text-13 font-semibold text-ink">Paste days</h3>
      {placing === null ? (
        <>
          <div className="flex flex-col gap-1.5">
            <label htmlFor={id} className="text-13 text-fg-secondary">
              Days, as the brief gives them
            </label>
            <textarea
              id={id}
              value={text}
              rows={10}
              spellCheck={false}
              placeholder={'DAY 3 NEW BUSINESSES\nid,name,email,…\n\nDAY 3 REPLIES\nthread,received_at,message\n…'}
              onChange={(event) => setText(event.target.value)}
              className="w-full resize-y rounded-md border border-line-input bg-white px-3 py-2.5 font-mono text-12 leading-5 text-fg-body placeholder:text-fg-muted"
            />
            <p className="m-0 text-12 text-fg-muted">
              Each CSV block is placed by its header row. A day the text gives no date for starts on{' '}
              {startDate ? longDate(startDate) : 'the date you give it'}.
            </p>
          </div>
          {refusal !== undefined && (
            <div role="alert" className="rounded bg-danger-bg px-3.5 py-3 text-14 text-danger-deep">
              {refusal}
            </div>
          )}
          <div className="flex justify-end gap-2.5">
            <Button variant="secondary" onClick={onDone}>
              Cancel
            </Button>
            <Button disabled={text.trim() === '' || split.isPending} onClick={place}>
              {split.isPending ? 'Placing…' : 'Place'}
            </Button>
          </div>
        </>
      ) : (
        <>
          {placing.files.length === 0 && (
            <p className="m-0 text-13 text-fg-muted">No business list, Fact changes or replies was found to save.</p>
          )}
          {placing.files.map((placed) => {
            const { heading, name } = INBOX_FILES.find((each) => each.file === placed.file)!
            return (
              <DatedFile
                key={placed.key}
                label={placed.day === null ? heading : `${heading}, Day ${placed.day}`}
                source={placed.heading ?? 'From the pasted text'}
                runDate={placed.runDate}
                onRunDate={(runDate) => setFile(placed.key, { runDate })}
                missingDate="Give the date it arrives on"
                file={name}
                text={placed.text}
                onText={(changed) => setFile(placed.key, { text: changed })}
                onRemove={() =>
                  setPlacing((was) => was && { ...was, files: was.files.filter((each) => each.key !== placed.key) })
                }
              />
            )
          })}
          {placing.notSaved.length > 0 && (
            <ul className="m-0 flex list-none flex-col gap-1 p-0 text-13 text-fg-secondary">
              {placing.notSaved.map((each) => (
                <li key={each.line}>
                  Line {each.line}: {each.why}
                </li>
              ))}
            </ul>
          )}
          <SaveBar
            note={`Saves ${plural(new Set(placing.files.map((placed) => placed.runDate)).size, 'date')}, each checked as a run of it would read it.`}
            refusal={refusal}
            pending={saving}
            onCancel={onDone}
            onSave={() => void saveEach(placing.files)}
          />
        </>
      )}
    </div>
  )
}

/** The fragment's day files with their dates, and what is not saved from here. */
function placingOf(split: Schemas['SplitBrief']): Placing {
  const files: Placed[] = []
  const notSaved: Placing['notSaved'] = []
  split.blocks.forEach((block, key) => {
    if (block.kind === 'fact sheet') notSaved.push({ line: block.line, why: 'A Fact sheet: replace it in its own section' })
    else if (block.kind === 'do-not-contact list')
      notSaved.push({ line: block.line, why: 'A do-not-contact list: replace it in its own section' })
    else
      files.push({
        key,
        file: block.kind,
        runDate: block.run_date ?? '',
        text: block.text,
        day: block.day,
        heading: block.heading,
      })
  })
  for (const text of split.unplaced) notSaved.push({ line: text.line, why: `Not placed: ${text.reason}` })
  return { files, notSaved: notSaved.sort((a, b) => a.line - b.line) }
}

/**
 * Each date's files to save, oldest first; or why they cannot be saved: a file with no date, a
 * date the Client already has (its files change in its own row), or a date with two files of one
 * kind.
 */
function daysToSave(files: Placed[], taken: string[]): { days: [string, InboxFiles][] } | { refusal: string } {
  if (files.length === 0) return { refusal: 'There is nothing to save' }
  if (files.some((placed) => placed.runDate === '')) return { refusal: 'Give each file the date it arrives on' }
  const days = new Map<string, InboxFiles>()
  for (const placed of files) {
    if (taken.includes(placed.runDate)) {
      return { refusal: `${longDate(placed.runDate)} is already an inbox date: change its files in its row` }
    }
    const day = days.get(placed.runDate) ?? {}
    if (day[placed.file] !== undefined) {
      const { heading } = INBOX_FILES.find((each) => each.file === placed.file)!
      return { refusal: `${longDate(placed.runDate)} has two of: ${heading}. Change the date of one` }
    }
    days.set(placed.runDate, { ...day, [placed.file]: placed.text })
  }
  return { days: [...days].sort(([a], [b]) => a.localeCompare(b)) }
}
