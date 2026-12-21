import { useSuspenseQuery } from '@tanstack/react-query'
import { useId, useState } from 'react'

import { Button } from '@/components/ui/button'
import type { Schemas } from '@/lib/api/client'
import { longDate, plural } from '@/lib/format'
import { formatsQuery, useAddInboxDays, useClient, usePlaceDays } from '@/lib/queries'

import { DatedFile } from './dated-file'
import { SaveBar } from './edit-in-place'
import { formatOf, INBOX_FILE_HEADINGS } from './setup'

/**
 * Paste days: later days' data in the Brief's shape ("DAY 3 NEW BUSINESSES" and its CSV, "DAY 3
 * REPLIES" and its CSV). The API places each file on a date, as a whole Brief is split, a day the
 * text gives no date for starting the day after the Client's last inbox date, and says why any
 * file could not be saved where it is placed. The person confirms or changes each file's date,
 * then every date is added at once, or none is. A Fact sheet or do-not-contact list in the text
 * is listed, not saved: each is replaced in its own section.
 */

/** A placed file as the person confirms it. */
interface Placed {
  /** Stays with the file while others are removed. */
  key: number
  file: Schemas['NewInboxFile']
  /** Why the API says it could not be saved where it was placed; dropped once its date changes. */
  problem: string | null
}

interface Placing {
  files: Placed[]
  notSaved: Schemas['NotSaved'][]
}

export function PasteDaysForm({
  startDate,
  onDone,
}: {
  /** The day after the Client's last inbox date, where an undated day starts. */
  startDate: string | null
  onDone: () => void
}) {
  const id = useId()
  const client = useClient()
  const formats = useSuspenseQuery(formatsQuery).data
  const place = usePlaceDays(client)
  const add = useAddInboxDays(client)
  const [text, setText] = useState('')
  const [placing, setPlacing] = useState<Placing | null>(null)
  const [refusal, setRefusal] = useState<string>()

  const placeText = () => {
    setRefusal(undefined)
    place.mutate(text, {
      onSuccess: (placed) =>
        setPlacing({
          files: placed.files.map((file, key) => ({
            key,
            file,
            problem: placed.problems.find((problem) => problem.file === key)?.cause ?? null,
          })),
          notSaved: placed.not_saved,
        }),
      onError: (error) => setRefusal(error.message),
    })
  }

  const setFile = (key: number, changed: Partial<Schemas['NewInboxFile']>) =>
    setPlacing(
      (was) =>
        was && {
          ...was,
          files: was.files.map((placed) =>
            placed.key === key ? { key, file: { ...placed.file, ...changed }, problem: null } : placed,
          ),
        },
    )

  const save = (files: Placed[]) => {
    if (add.isPending) return
    setRefusal(undefined)
    add.mutate(
      files.map((placed) => placed.file),
      { onSuccess: onDone, onError: (error) => setRefusal(error.message) },
    )
  }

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
              placeholder={'DAY 3 NEW BUSINESSES\nid,name,email,…\n\nDAY 3 REPLIES\n…'}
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
            <Button disabled={text.trim() === '' || place.isPending} onClick={placeText}>
              {place.isPending ? 'Placing…' : 'Place'}
            </Button>
          </div>
        </>
      ) : (
        <>
          {placing.files.length === 0 && (
            <p className="m-0 text-13 text-fg-muted">No business list, Fact changes or replies was found to save.</p>
          )}
          {placing.files.map(({ key, file, problem }) => {
            const heading = INBOX_FILE_HEADINGS[file.file]
            return (
              <DatedFile
                key={key}
                label={file.day == null ? heading : `${heading}, Day ${file.day}`}
                source={file.heading ?? 'From the pasted text'}
                runDate={file.run_date ?? ''}
                onRunDate={(runDate) => setFile(key, { run_date: runDate === '' ? null : runDate })}
                missingDate="Give the date it arrives on"
                file={formatOf(formats, file.file).name}
                text={file.text}
                onText={(changed) => setFile(key, { text: changed })}
                onRemove={() =>
                  setPlacing((was) => was && { ...was, files: was.files.filter((each) => each.key !== key) })
                }
              >
                {problem !== null && (
                  <div role="alert" className="rounded bg-danger-bg px-3.5 py-3 text-14 text-danger-deep">
                    {problem}
                  </div>
                )}
              </DatedFile>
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
            note={`Saves ${plural(new Set(placing.files.map(({ file }) => file.run_date)).size, 'date')} at once, each checked as a run of it would read it.`}
            refusal={refusal}
            pending={add.isPending}
            onCancel={onDone}
            onSave={() => save(placing.files)}
          />
        </>
      )}
    </div>
  )
}
