import * as AlertDialog from '@radix-ui/react-alert-dialog'
import { useRef } from 'react'

import { Button, Kbd } from '@/components/ui/button'

/** What a confirmation says: the question, what will happen, and the confirming button. */
export interface Confirmation {
  /** The question, naming what it acts on: "Approve all 3 waiting Drafts?" */
  title: string
  /** What will happen, in plain words: "Each is written to the Outbox file… Nothing is sent." */
  description: string
  /** The confirming button: the action's own name ("Approve all 3", "Reject"). */
  confirmLabel: string
}

export interface ConfirmDialogProps extends Confirmation {
  open: boolean
  /** Called with false when the person cancels or confirms. */
  onOpenChange: (open: boolean) => void
  /** Does the action, once the person confirms. */
  onConfirm: () => void
}

/**
 * Asks before an action that cannot be undone. Every such action asks here first; an action that
 * leaves a Draft waiting for review (saving an edit, drafting from Guidance) does not. The
 * confirming button has focus when it opens, so Enter confirms; Esc or Cancel closes it and
 * nothing happens. Focus goes back to where it was.
 */
export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel,
  onConfirm,
}: ConfirmDialogProps) {
  const confirm = useRef<HTMLButtonElement>(null)
  const before = useRef<Element | null>(null)
  return (
    <AlertDialog.Root open={open} onOpenChange={onOpenChange}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 z-50 bg-ink/40" />
        <AlertDialog.Content
          className="fixed top-1/2 left-1/2 z-50 flex w-[calc(100%-32px)] max-w-[460px] -translate-1/2 flex-col gap-3 rounded-md border border-line bg-white p-6 shadow-draft"
          onOpenAutoFocus={(event) => {
            event.preventDefault()
            before.current = document.activeElement
            confirm.current?.focus()
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault()
            if (before.current instanceof HTMLElement && before.current.isConnected) {
              before.current.focus()
            }
          }}
          onKeyDown={(event) => {
            // Holding Enter down does not confirm: only a fresh press does.
            if (event.key === 'Enter' && event.repeat) event.preventDefault()
          }}
        >
          <AlertDialog.Title className="serif m-0 text-24">{title}</AlertDialog.Title>
          <AlertDialog.Description className="m-0 text-14 text-fg-secondary">
            {description}
          </AlertDialog.Description>
          <div className="mt-2 flex flex-wrap justify-end gap-2.5">
            <AlertDialog.Cancel asChild>
              <Button variant="secondary">
                Cancel <Kbd className="bg-neutral-bg text-neutral-fg">Esc</Kbd>
              </Button>
            </AlertDialog.Cancel>
            <AlertDialog.Action asChild>
              <Button ref={confirm} onClick={onConfirm}>
                {confirmLabel} <Kbd className="bg-white/20 text-white">Enter</Kbd>
              </Button>
            </AlertDialog.Action>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  )
}
