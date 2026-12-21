import type { Schemas } from '@/lib/api/client'
import type { IdentityLines, Rules, Skill } from '@/features/setup/forms'

/**
 * New Client's review: everything a new Client is made from, as the person checks and edits it
 * before Create. Its data comes from the Brief's CSV blocks, word for word; its rules, identity
 * and Skill from the Brief reader's proposal, or empty when there is none.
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

/** The rules file, the identity and the Skill: what the Brief reader proposes. */
export interface ProposedSetup {
  identity: IdentityLines
  skill: Skill
  rules: Rules
}

/** What the Brief reader made of the Brief: its proposal, with what reading the Brief cost and
 * every part that fails as Create checks it; or why it could not propose. */
export type Reading = { proposal: Schemas['ProposedSetup'] } | { failure: string }

export interface Review extends ProposedSetup {
  factSheet: string
  doNotContactList: string
  inbox: ReviewInboxFile[]
  /** Data the splitter found in the Brief but could not place. */
  unplaced: Schemas['UnplacedText'][]
  /** What the Brief reader made of the Brief; null for a review started without one. */
  reading: Reading | null
  /** The folder name the person typed; null while it follows the identity's name. */
  folder: string | null
}

/** The rules, identity and Skill before anything is proposed or typed. The column mapping holds
 * the fields every Client must map. */
export const EMPTY_SETUP: ProposedSetup = {
  identity: {
    name: '',
    sender_name: '',
    sign_off: '',
    unsubscribe_line: '',
    first_email_subject: '',
    tagline: null,
  },
  skill: { name: '', description: '', body: '' },
  rules: {
    columns: [
      { field: 'id', column: '' },
      { field: 'business', column: '' },
      { field: 'email', column: '' },
    ],
    field_rules: [],
    judgement_rules: [],
    first_email_leaves_out: [],
    handoff_topics: [],
    stop_keywords: [],
    promise_wording: [],
  },
}

const EMPTY_FACT_SHEET = 'fact,detail\n'
/** A Brief with no do-not-contact list gets an empty one with its header. */
const EMPTY_DO_NOT_CONTACT_LIST = 'email_domain,added\n'

/**
 * The review of a split Brief (null to start without one), with its rules, identity and Skill
 * from the Brief reader's proposal, if it made one, or else empty. The Fact sheet and the
 * do-not-contact list are their blocks; every day's block is an inbox file with its date. The
 * data is never the Brief reader's.
 */
export function reviewFrom(split: Schemas['SplitBrief'] | null, reading: Reading | null = null): Review {
  const blocks = split?.blocks ?? []
  const whole = (kind: Schemas['BlockKind']) => blocks.find((block) => block.kind === kind)?.text
  const proposed = reading !== null && 'proposal' in reading ? reading.proposal : EMPTY_SETUP
  return {
    identity: proposed.identity,
    skill: proposed.skill,
    rules: proposed.rules,
    factSheet: whole('fact sheet') ?? EMPTY_FACT_SHEET,
    doNotContactList: whole('do-not-contact list') ?? EMPTY_DO_NOT_CONTACT_LIST,
    inbox: blocks.flatMap((block, key) =>
      block.kind === 'fact sheet' || block.kind === 'do-not-contact list'
        ? []
        : [
            {
              key,
              file: block.kind,
              runDate: block.run_date ?? '',
              text: block.text,
              from: { day: block.day, heading: block.heading },
            },
          ],
    ),
    unplaced: split?.unplaced ?? [],
    reading,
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

/** What Create sends. */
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

/** The rows of a CSV text, each a list of its fields; a quoted field may hold commas, doubled
 * quotes and line breaks. Blank lines are no rows. */
function csvRows(text: string): string[][] {
  const rows: string[][] = []
  let row: string[] = []
  let field = ''
  let quoted = false
  for (let at = 0; at < text.length; at++) {
    const character = text[at]!
    if (quoted) {
      if (character === '"' && text[at + 1] === '"') {
        field += '"'
        at++
      } else if (character === '"') quoted = false
      else field += character
    } else if (character === '"') quoted = true
    else if (character === ',') {
      row.push(field)
      field = ''
    } else if (character === '\n' || character === '\r') {
      if (character === '\r' && text[at + 1] === '\n') at++
      row.push(field)
      if (row.some(Boolean)) rows.push(row)
      row = []
      field = ''
    } else field += character
  }
  row.push(field)
  if (row.some(Boolean)) rows.push(row)
  return rows
}

