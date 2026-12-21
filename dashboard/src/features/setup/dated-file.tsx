import { type ReactNode, useId } from 'react'

import { Button } from '@/components/ui/button'
import { Pill } from '@/components/ui/pill'

import { CsvBox } from './csv-box'

/**
 * One inbox file placed from a Brief, or added on its own: its kind and where it came from, its
 * date to set or confirm, and its text in a box with Upload. Named as a group by `label`
 * ("Business list, Day 3"). Nothing here saves.
 */
export function DatedFile({
  label,
  source,
  runDate,
  onRunDate,
  missingDate,
  file,
  text,
  onText,
  onRemove,
  children,
}: {
  label: string
  /** Where it came from: the Brief's heading over it, or how it was added. */
  source: string
  /** "2027-01-05", or '' while it has none. */
  runDate: string
  onRunDate: (runDate: string) => void
  /** What to say while it has no date. */
  missingDate: string
  /** The file it is saved as, such as "prospects.csv". */
  file: string
  text: string
  onText: (text: string) => void
  onRemove: () => void
  /** Shown above the box, such as why the file was refused. */
  children?: ReactNode
}) {
  const dateId = useId()
  return (
    <div role="group" aria-label={label} className="flex flex-col gap-3 rounded-md border border-line bg-white px-4 py-3.5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-0.5">
          <h4 className="m-0 text-13 font-semibold text-ink">{label}</h4>
          <span className="text-12 [overflow-wrap:anywhere] text-fg-muted">{source}</span>
        </div>
        <div className="flex items-end gap-2.5">
          <div className="flex flex-col gap-1.5">
            <label htmlFor={dateId} className="text-12 font-medium text-fg-secondary">
              Date
            </label>
            <input
              id={dateId}
              type="date"
              value={runDate}
              onChange={(event) => onRunDate(event.target.value)}
              className="min-h-9 w-[180px] rounded-md border border-line-input bg-white px-3 text-14 text-fg-body tabular-nums"
            />
          </div>
          <Button variant="secondary" size="sm" aria-label={`Remove ${label}`} onClick={onRemove}>
            Remove
          </Button>
        </div>
      </div>
      {runDate === '' && (
        <Pill tone="amber" className="self-start whitespace-normal">
          {missingDate}
        </Pill>
      )}
      {children}
      <CsvBox file={file} value={text} onChange={onText} />
    </div>
  )
}
