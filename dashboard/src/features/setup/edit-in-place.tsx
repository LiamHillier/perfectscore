import { type ReactNode, useState } from 'react'

import { Button } from '@/components/ui/button'
import { useClient } from '@/lib/queries'

/**
 * Editing a Setup section in place: Edit opens the section's form where it stands; Save and
 * Cancel close it. A refused save shows the API's reason beside the buttons and leaves the form as
 * typed, so it can be fixed and saved again. Nothing changes until Save.
 */

/** The Edit button in a section's heading. */
export function EditButton({ onClick, disabled = false }: { onClick: () => void; disabled?: boolean }) {
  return (
    <Button size="sm" variant="secondary" disabled={disabled} onClick={onClick}>
      Edit
    </Button>
  )
}

/** Save and Cancel under a form opened in place, with what saving does and any refusal. */
export function SaveBar({
  note,
  refusal,
  pending,
  onSave,
  onCancel,
}: {
  note: ReactNode
  refusal: string | undefined
  pending: boolean
  onSave: () => void
  onCancel: () => void
}) {
  return (
    <div className="flex flex-col gap-3">
      {refusal !== undefined && (
        <div role="alert" className="flex flex-col gap-1 rounded bg-danger-bg px-3.5 py-3">
          <span className="text-12 font-medium text-danger-fg">Not saved · the file is unchanged</span>
          <span className="text-14 [overflow-wrap:anywhere] text-danger-deep">{refusal}</span>
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-3">
        <p className="m-0 flex-[1_1_220px] text-13 text-fg-muted">{note}</p>
        <div className="flex gap-2.5">
          <Button variant="secondary" disabled={pending} onClick={onCancel}>
            Cancel
          </Button>
          <Button disabled={pending} onClick={onSave}>
            {pending ? 'Saving…' : 'Save'}
          </Button>
        </div>
      </div>
    </div>
  )
}

/**
 * A refusal as the form shows it. The API names a file a run would stop on by its full path, as the
 * run's alert does; the form names it from inside the Client's folder ("fact-sheet.csv: …").
 */
export function refusalText(error: Error, client: string): string {
  const message = error.message
  const folder = new RegExp(`^.*?[\\\\/]${client.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}[\\\\/]`)
  return message.replace(folder, '')
}

/** A save the API may refuse, with the one-line reason it gives. */
interface Save<T> {
  mutate: (value: T, options: { onSuccess: () => void; onError: (error: Error) => void }) => void
  isPending: boolean
}

/**
 * A form opened in place over a part's saved value: the value being edited (null while the
 * section shows what is saved) and why the last save was refused. A refused save keeps the
 * person's input; a save that works closes the form, and the save itself refreshes every read.
 */
export function useEditInPlace<T>(save: Save<T>) {
  const client = useClient()
  const [editing, setEditing] = useState<T | null>(null)
  const [refusal, setRefusal] = useState<string>()
  const close = () => {
    setEditing(null)
    setRefusal(undefined)
  }
  return {
    editing,
    refusal,
    pending: save.isPending,
    open: (value: T) => {
      setEditing(value)
      setRefusal(undefined)
    },
    change: setEditing,
    cancel: close,
    save: (value: T) => {
      if (save.isPending) return
      setRefusal(undefined)
      save.mutate(value, {
        onSuccess: close,
        onError: (error) => setRefusal(refusalText(error, client)),
      })
    },
  }
}
