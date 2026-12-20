import { cva, type VariantProps } from 'class-variance-authority'
import type { ComponentProps } from 'react'

import { cn } from '@/lib/utils'

/**
 * The design's buttons: 44px high with 6px corners and a 14px label at 500. `default` is the
 * green primary action (Approve); `secondary` is white with a hairline (Reject, Approve all);
 * `outline` is white with a green border, for a first action that is not the main one; `link`
 * is a green text button ("Show full email"). Size `sm` is 36px high with a 13px label, for the
 * top bar.
 */
const buttonVariants = cva(
  'inline-flex shrink-0 items-center justify-center gap-2.5 rounded-md border text-14 font-medium whitespace-nowrap disabled:cursor-not-allowed disabled:opacity-50',
  {
    variants: {
      variant: {
        default: 'border-primary bg-primary text-primary-foreground hover:bg-brand-hover',
        secondary: 'border-line-control bg-white text-ink hover:bg-page',
        outline: 'border-primary bg-white text-primary hover:bg-brand-tint',
        link: 'border-transparent bg-transparent text-13 text-primary hover:text-brand-hover',
      },
      size: {
        default: 'min-h-11 px-4',
        sm: 'min-h-9 gap-2 px-3 text-13',
        link: 'min-h-11 px-0',
      },
    },
    defaultVariants: { variant: 'default', size: 'default' },
  },
)

function Button({
  className,
  variant,
  size,
  type = 'button',
  ...props
}: ComponentProps<'button'> & VariantProps<typeof buttonVariants>) {
  return (
    <button
      type={type}
      data-slot="button"
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

/** The key that does a button's action, drawn inside it. Hidden from screen readers. */
function Kbd({ className, ...props }: ComponentProps<'span'>) {
  return (
    <span
      aria-hidden="true"
      className={cn('rounded px-[5px] font-mono text-11', className)}
      {...props}
    />
  )
}

export { Button, buttonVariants, Kbd }
