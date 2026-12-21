import type { ReactNode } from 'react'

import { cn } from '@/lib/utils'

/**
 * A Setup section: a white card with a serif heading, an optional note beside it (where the part
 * comes from), and an optional action after the note, such as Edit.
 */
export function Section({
  label,
  note,
  mono = false,
  action,
  children,
  className,
}: {
  label: string
  note?: ReactNode
  mono?: boolean
  action?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section
      aria-label={label}
      className={cn('flex flex-col rounded-md border border-line bg-white', className)}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2 px-5 pt-[18px] pb-3.5">
        <h2 className="serif m-0 text-24">{label}</h2>
        {(note !== undefined || action !== undefined) && (
          <div className="flex flex-wrap items-center gap-3">
            {note !== undefined && (
              <span className={cn('text-12 text-fg-muted', mono && 'font-mono')}>{note}</span>
            )}
            {action}
          </div>
        )}
      </div>
      {children}
    </section>
  )
}

/** The design's tables in a section: hairlines between rows, none under the last. */
export const TABLE = 'w-full border-separate border-spacing-0 text-13 [&_tbody_tr:last-child>*]:border-b-0'
export const TH = 'border-b border-line-subtle px-4 py-3 text-left align-top text-12 font-medium text-fg-muted'
export const TD = 'border-b border-line-subtle px-4 py-[13px] text-left align-top font-normal'
