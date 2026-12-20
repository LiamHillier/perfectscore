import type { Schemas } from '@/lib/api/client'
import { sentence } from '@/lib/format'

/**
 * A Prospect's fields as the API gives them: every field the Client's rules file maps, but its
 * notes, in the rules file's order. Nothing here knows any Client's field names but the three the
 * pipeline itself needs.
 */

export type ProspectField = Schemas['ProspectField']

/** The fields every Client maps, which the screens show in their own places: the Prospect's id,
 * its Business's name and its email address. */
const PIPELINE_FIELDS = new Set(['id', 'business', 'email'])

/** A field's value, when the Client's list has it. */
export function fieldValue(fields: readonly ProspectField[], name: string): string | undefined {
  return fields.find((field) => field.name === name)?.value
}

/** The Client's own fields that describe the Business, each with a value, in rules-file order. */
export function describingFields(fields: readonly ProspectField[]): ProspectField[] {
  return fields
    .filter((field) => !PIPELINE_FIELDS.has(field.name) && field.value.trim())
    .map((field) => ({ name: field.name, value: field.value.trim() }))
}

/** A field's name as a label: "email_source" -> "Email source". */
export function fieldLabel(name: string): string {
  return sentence(name.replace(/_/g, ' '))
}
