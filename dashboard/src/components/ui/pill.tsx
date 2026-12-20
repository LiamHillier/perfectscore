import { cva, type VariantProps } from 'class-variance-authority'
import type { ComponentProps } from 'react'

import { cn } from '@/lib/utils'

/** The design's pills: a status or a kind in a rounded label, with an optional leading dot. */
const pillVariants = cva(
  'inline-flex items-center gap-1.5 rounded-full px-[9px] py-[3px] text-12 font-medium whitespace-nowrap',
  {
    variants: {
      tone: {
        neutral: 'bg-neutral-bg text-neutral-fg',
        green: 'bg-brand-tint text-brand',
        amber: 'bg-warn-bg text-warn-fg',
        red: 'bg-danger-bg text-danger-fg',
      },
    },
    defaultVariants: { tone: 'neutral' },
  },
)

const dots = {
  neutral: 'bg-neutral-dot',
  green: 'bg-brand-dot',
  amber: 'bg-warn-dot',
  red: 'bg-danger-dot',
} as const

type PillProps = ComponentProps<'span'> & VariantProps<typeof pillVariants> & { dot?: boolean }

function Pill({ className, tone, dot = false, children, ...props }: PillProps) {
  return (
    <span className={cn(pillVariants({ tone, className }))} {...props}>
      {dot && (
        <span aria-hidden="true" className={cn('size-1.5 rounded-full', dots[tone ?? 'neutral'])} />
      )}
      {children}
    </span>
  )
}

export { Pill, pillVariants }
