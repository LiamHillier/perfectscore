import type { ComponentProps } from 'react'

import { cn } from '@/lib/utils'

/**
 * How the dashboard fills the window like an app. The page itself never scrolls: the shell is as
 * tall as the window, and under the top bar each screen gets the rest of it as a flex column. Only
 * the parts that hold long content scroll, each on its own, and each in a Scroll:
 *
 * - A screen that reads as one page (Setup, Runs) is a single Scroll.
 * - A column whose heading, filters or footer stay in view is a Pane: those parts, and one Scroll
 *   between them that takes the rest of the Pane's height.
 * - Panes or Scrolls side by side in a row are each as tall as the row; give each its width with a
 *   flex class (`flex-[3_1_440px]`).
 *
 * In a window narrower than the `md` breakpoint the shell stacks, as the design's wrapping does, and
 * the window scrolls as one page: with no fixed height above them, Panes and Scrolls are as tall as
 * their content.
 *
 * Every part that scrolls, these and any box inside one that scrolls a wide table, is `relative`:
 * the containing block of what it holds. Without it, something absolutely positioned inside, such
 * as a label only a screen reader reads, is placed against the page and makes the page scroll.
 */

/**
 * A part that scrolls on its own. It takes the rest of the column it sits in, and never gets so
 * short that its content cannot be reached: in a very short window the Pane around it scrolls.
 */
export function Scroll({ className, ...props }: ComponentProps<'div'>) {
  return (
    <div
      data-slot="scroll"
      className={cn('relative min-h-24 min-w-0 flex-1 overflow-y-auto', className)}
      {...props}
    />
  )
}

/**
 * A column with parts that stay in view around one Scroll. If the window is too short even for
 * the parts that stay, the whole Pane scrolls, so nothing is cut off.
 */
export function Pane({ className, ...props }: ComponentProps<'div'>) {
  return (
    <div
      data-slot="pane"
      className={cn('relative flex min-h-0 min-w-0 flex-col overflow-y-auto', className)}
      {...props}
    />
  )
}
