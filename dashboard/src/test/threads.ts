import type { Schemas } from '@/lib/api/client'

/**
 * A Thread's parts as the API gives them, each built from what it shares with another, so a test
 * types each stored fact once: an email is the Draft a person approved, with its subject, text
 * and kind; an Outbox entry is the same Draft; a reply carries the identifier its decision, its
 * Hand-offs and any Stop name it by.
 */

type Draft = Schemas['Draft']
type Message = Schemas['Message']

/** What a Draft that passed was put through: four code checks, then the Reviewer. */
export const PASSED_CHECKS: Schemas['CheckResult'][] = [
  { name: "Client's name", passed: true, reason: 'Names Perfect Score' },
  { name: 'Unsubscribe line', passed: true, reason: 'Has the unsubscribe line' },
  { name: 'Promise wording', passed: true, reason: 'Uses no promise wording' },
  { name: 'Customer details', passed: true, reason: 'Asks for no customer details' },
  { name: 'Reviewer', passed: true, reason: 'Every claim is in the Facts used' },
]

/** The email a Draft became when a person approved it at `at`. */
export function approvedEmail(draft: Draft, at: string): Message {
  return {
    kind: 'email',
    at,
    subject: draft.subject,
    text: draft.text,
    draft_id: draft.id,
    draft_kind: draft.kind,
    reply_id: null,
  }
}

/** The Outbox entry of a Draft a person approved at `at`. */
export function outboxEntry(draft: Draft, at: string): Schemas['OutboxEntry'] {
  return {
    draft_id: draft.id,
    thread: draft.thread,
    business: draft.business,
    kind: draft.kind,
    recipient: draft.recipient,
    subject: draft.subject,
    text: draft.text,
    approved_at: at,
  }
}

/** A reply the Business sent, received at `at`, named by `id`. */
export function receivedReply(id: string, at: string, text: string): Message {
  return { kind: 'reply', at, subject: null, text, draft_id: null, draft_kind: null, reply_id: id }
}
