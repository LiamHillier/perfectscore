import { useState } from 'react'

import { Button } from '@/components/ui/button'

/** A save the API may refuse, with the one-line reason it gives. */
interface Save<T> {
  mutate: (value: T, options: { onSuccess: () => void; onError: (error: Error) => void }) => void
  isPending: boolean
}

/**
 * A Setup section's edit in place: the value being edited (null while the section only shows
 * what is saved), and the reason the last save was refused. A refused save keeps the person's
 * input; a save that works closes the form, and every read is refreshed by the save itself.
 */
export function useEditing<T>(save: Save<T>) {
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
      save.mutate(value, { onSuccess: close, onError: (error) => setRefusal(error.message) })
    },
  }
}

/** Below a form: why the last save was refused, if it was, beside Cancel and Save. */
export function SaveBar({
  refusal,
  pending,
  onCancel,
  onSave,
}: {
  refusal: string | undefined
  pending: boolean
  onCancel: () => void
  onSave: () => void
}) {
  return (
    <div className="flex flex-col gap-3 border-t border-line pt-3.5">
      {refusal !== undefined && (
        <div role="alert" className="flex flex-col gap-1 rounded bg-danger-bg px-3.5 py-3">
          <span className="text-12 font-medium text-danger-fg">Not saved · the file is unchanged</span>
          <span className="text-14 [overflow-wrap:anywhere] text-danger-deep">{refusal}</span>
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-3">
        <p className="m-0 flex-[1_1_220px] text-13 text-fg-muted">
          Saving checks the file as a run reads it. The next run uses it; earlier runs keep their
          decisions.
        </p>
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
