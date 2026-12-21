import type { Schemas } from '@/lib/api/client'
import { sentence } from '@/lib/format'

/** The short wording the Setup screen composes from what the API returns. Nothing here is
 * specific to a Client. */

export type Setup = Schemas['Setup']
export type SetupProblem = Schemas['SetupProblem']
export type SetupPart = Schemas['ClientPart']
export type FieldRule = Schemas['SetupFieldRule']

/** A Field rule's value as the screen writes it: a list joined with commas, a range "A to B". */
export function ruleValue(rule: FieldRule): string {
  const { value } = rule
  if (value === null) return ''
  const values = typeof value === 'string' ? [value] : value
  return values
    .map((text) => (rule.operator === 'in ranges' ? text.replace('-', ' to ') : text))
    .join(', ')
}

/** Each part of the setup, named as a sentence names it. */
const PART_NAMES: Record<SetupPart, string> = {
  folder: "the Client's folder name",
  identity: 'the identity file',
  skill: 'the Skill file',
  rules: 'the rules file',
  'fact sheet': 'the Fact sheet',
  'do-not-contact list': 'the do-not-contact list',
  inbox: 'an inbox file',
}

export function partName(part: SetupPart): string {
  return PART_NAMES[part]
}

/** The problem that leaves a part out, if one does. */
export function problemWith(setup: Setup, part: SetupPart): SetupProblem | undefined {
  return setup.problems.find((problem) => problem.part === part)
}

/** The pill beside the heading: whether the rules and identity files are valid. */
export function validity(setup: Setup): { valid: boolean; label: string } {
  const invalid = (['rules', 'identity'] as const).filter((part) => problemWith(setup, part))
  if (invalid.length === 0) return { valid: true, label: 'Rules and identity files are valid' }
  if (invalid.length === 2) return { valid: false, label: 'The rules and identity files are not valid' }
  return { valid: false, label: `${sentence(partName(invalid[0]!))} is not valid` }
}

export type Formats = Schemas['Formats']
export type InboxFile = Schemas['InboxFile']
export type DataFileKind = Schemas['DataFileFormat']['kind']

/** How each inbox file is headed on the screen. */
export const INBOX_FILE_HEADINGS: Record<InboxFile, string> = {
  'business list': 'Business list',
  'fact changes': 'Fact changes',
  replies: 'Replies',
}

/** How a data file of the kind is written, as the API gives it: its file name, and the header
 * row every Client's has (null for a business list, whose columns are the Client's own). */
export function formatOf(formats: Formats, kind: DataFileKind): Schemas['DataFileFormat'] {
  const format = formats.data_files.find((each) => each.kind === kind)
  if (format === undefined) throw new Error(`The API gives no format for ${kind}`)
  return format
}

/** A new file of the kind: its header row and nothing under it; empty for a business list. */
export function emptyFile(formats: Formats, kind: DataFileKind): string {
  const { header } = formatOf(formats, kind)
  return header === null ? '' : `${header}\n`
}
