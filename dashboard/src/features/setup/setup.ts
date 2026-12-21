import type { Schemas } from '@/lib/api/client'
import { sentence } from '@/lib/format'

/** The short wording the Setup screen composes from what the API returns. Nothing here is
 * specific to a Client. */

export type Setup = Schemas['Setup']
export type SetupProblem = Schemas['SetupProblem']
export type SetupPart = Schemas['SetupPart']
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
  identity: 'the identity file',
  skill: 'the Skill file',
  rules: 'the rules file',
  'fact sheet': 'the Fact sheet',
  'do-not-contact list': 'the do-not-contact list',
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

/** An inbox date's files, in the order a day lists them, each with the file it is saved as. */
export const INBOX_FILES: { file: Schemas['InboxFile']; name: string; heading: string }[] = [
  { file: 'business list', name: 'prospects.csv', heading: 'Business list' },
  { file: 'fact changes', name: 'fact-changes.csv', heading: 'Fact changes' },
  { file: 'replies', name: 'replies.csv', heading: 'Replies' },
]
