import type { Schemas } from '@/lib/api/client'
import { csvRows } from '@/lib/csv'
import type { IdentityLines, Rules, Skill } from '@/features/setup/forms'

/**
 * New Client's review: everything a new Client is made from, as the person checks and edits it
 * before Create. The API gives it whole, from the Brief: its data split from the Brief word for
 * word, and its rules, identity and Skill from the Brief reader's proposal, or empty without one.
 * Nothing here merges, places or checks: the API does each.
 */

export type InboxFile = Schemas['InboxFile']
export type NewClientProblem = Schemas['NewClientProblem']
export type NewClientPart = Schemas['NewClientPart']

/** One inbox file in the review: a block of the Brief, or one the person pasted or uploaded. */
export interface ReviewInboxFile {
  /** Stays with the file while others are added and removed. */
  key: number
  file: InboxFile
  /** "2027-01-05", or '' while it has none: Create is refused until it has one. */
  runDate: string
  text: string
  /** Where in the Brief it was read from; null for a file added in the review. */
  from: { day: number | null; heading: string | null } | null
}

/** What the Brief reader made of the Brief: what reading it cost, or why it could not propose. */
export type Reading = { usage: Schemas['Usage'] } | { failure: string }

export interface Review {
  identity: IdentityLines
  skill: Skill
  rules: Rules
  factSheet: string
  doNotContactList: string
  inbox: ReviewInboxFile[]
  /** Data the splitter found in the Brief but could not place. */
  unplaced: Schemas['UnplacedText'][]
  /** What to notice about how the Brief was read, such as a missing do-not-contact list. */
  notices: string[]
  /** What the Brief reader made of the Brief; null for a review started without it. */
  reading: Reading | null
  /** The folder name the person typed; null while it follows the identity's name. */
  folder: string | null
}

/** The review the API gave, as the screen edits it, with what the Brief reader made of the
 * Brief: what it cost, or why it gave no proposal (the review is then the Brief's by code). */
export function reviewOf(given: Schemas['NewClientReview'], failure: string | null = null): Review {
  const { client } = given
  return {
    identity: client.identity,
    skill: client.skill,
    rules: client.rules,
    factSheet: client.fact_sheet,
    doNotContactList: client.do_not_contact_list,
    inbox: (client.inbox ?? []).map((file, key) => ({
      key,
      file: file.file,
      runDate: file.run_date ?? '',
      text: file.text,
      from: { day: file.day ?? null, heading: file.heading ?? null },
    })),
    unplaced: given.unplaced,
    notices: given.notices,
    reading: failure !== null ? { failure } : given.usage ? { usage: given.usage } : null,
    folder: null,
  }
}

/** The folder a Client's name gives: lower case, with hyphens for everything else. */
export function folderFor(name: string): string {
  return name
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
}

/** The folder the review would make: the one typed, or else the identity's name's. */
export function folderOf(review: Review): string {
  return review.folder ?? folderFor(review.identity.name)
}

/** What Create, and the check before it, send. */
export function newClientOf(review: Review): Schemas['NewClient'] {
  return {
    folder: folderOf(review),
    identity: review.identity,
    skill: review.skill,
    rules: review.rules,
    fact_sheet: review.factSheet,
    do_not_contact_list: review.doNotContactList,
    inbox: review.inbox.map((given) => ({
      run_date: given.runDate === '' ? null : given.runDate,
      file: given.file,
      text: given.text,
    })),
  }
}

/** The Fact names a first email can leave out: the first column of the Fact sheet's rows. */
export function factNamesOf(factSheet: string): string[] {
  const [, ...rows] = csvRows(factSheet)
  return [...new Set(rows.map((row) => (row[0] ?? '').trim()).filter(Boolean))]
}
