import { csvRows } from '@/lib/csv'
import { plural } from '@/lib/format'
import { cn } from '@/lib/utils'

import { TABLE, TD, TH } from './section'

/** Rows shown before "and N more". */
const SHOWN = 50

/**
 * What a CSV file holds, as a table: its header row as the columns, then each row under it. Shown
 * under every CSV box, so what will be saved can be read as rows. A row with more or fewer fields
 * than the header shows them as they are; the API says whether a run would read the file.
 */
export function CsvTable({ text, label }: { text: string; label: string }) {
  const [header, ...rows] = csvRows(text)
  if (header === undefined) return <p className="m-0 text-12 text-fg-muted">The file is empty.</p>
  const width = Math.max(header.length, ...rows.map((row) => row.length))
  const columns = Array.from({ length: width }, (_, at) => header[at] ?? '')
  return (
    <div className="flex flex-col gap-1">
      <div className="relative max-h-[320px] overflow-auto rounded border border-line-subtle">
        <table aria-label={label} className={cn(TABLE, 'text-12')}>
          <thead className="sticky top-0 bg-surface-alt">
            <tr>
              {columns.map((column, at) => (
                <th key={at} scope="col" className={cn(TH, 'py-2 font-mono whitespace-nowrap')}>
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr>
                <td colSpan={width} className={cn(TD, 'py-2 text-fg-muted')}>
                  No rows under the header.
                </td>
              </tr>
            )}
            {rows.slice(0, SHOWN).map((row, index) => (
              <tr key={index}>
                {columns.map((_, at) => (
                  <td key={at} className={cn(TD, 'py-2 [overflow-wrap:anywhere] text-fg-body')}>
                    {row[at] ?? ''}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <span className="text-12 text-fg-muted">
        {plural(rows.length, 'row')}
        {rows.length > SHOWN && `, the first ${SHOWN} shown`}
      </span>
    </div>
  )
}
