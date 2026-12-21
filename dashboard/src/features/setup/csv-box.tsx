import { useId, useRef } from 'react'

import { Button } from '@/components/ui/button'

import { CsvTable } from './csv-table'

/**
 * A CSV file's text in a box, named by its file, with Upload to fill the box from a file on this
 * computer, and under it a table of the rows it holds. The text is saved word for word: nothing
 * here changes it.
 */
export function CsvBox({
  file,
  value,
  onChange,
  hint,
}: {
  /** The file it is saved as, such as "fact-sheet.csv". */
  file: string
  value: string
  onChange: (text: string) => void
  /** A line under the box, such as what an empty box means. */
  hint?: string
}) {
  const id = useId()
  const picker = useRef<HTMLInputElement>(null)
  const lines = value.split('\n').length
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label htmlFor={id} className="font-mono text-12 text-fg-secondary">
          {file}
        </label>
        <Button size="sm" variant="secondary" onClick={() => picker.current?.click()}>
          Upload
        </Button>
        <input
          ref={picker}
          type="file"
          accept=".csv,text/csv,text/plain"
          aria-label={`Upload ${file}`}
          className="sr-only"
          tabIndex={-1}
          onChange={async (event) => {
            const chosen = event.target.files?.[0]
            event.target.value = ''
            if (chosen) onChange(await chosen.text())
          }}
        />
      </div>
      <textarea
        id={id}
        value={value}
        spellCheck={false}
        onChange={(event) => onChange(event.target.value)}
        rows={Math.min(Math.max(lines + 1, 4), 16)}
        className="w-full resize-y rounded-md border border-line-input bg-white px-3 py-2.5 font-mono text-12 leading-5 whitespace-pre text-fg-body"
      />
      {hint && <p className="m-0 text-12 text-fg-muted">{hint}</p>}
      <CsvTable text={value} label={`Rows of ${file}`} />
    </div>
  )
}
