"""What the command line prints: the run report, the Approval queue, approvals, the Outbox
and a Thread."""

from collections import Counter
from collections.abc import Sequence

from outreach.core import RunResult
from outreach.domain import Decision, Draft, ItemKind, MessageKind, OutboxEntry, Outcome, Thread


def render_run_report(result: RunResult) -> str:
    """Every decision of a run, one line each, with its outcome, rule and reason."""
    if result.nothing_new:
        return (
            f"{result.client_name}: run of {result.run_date.isoformat()}: nothing new\n"
            "Every item for this date has already been processed. Nothing was changed.\n"
        )
    counts = Counter(decision.outcome for decision in result.decisions)
    tally = ", ".join(f"{outcome} {counts[outcome]}" for outcome in Outcome if counts[outcome])
    kinds = Counter(decision.item_kind for decision in result.decisions)
    read = f"Prospects read: {kinds[ItemKind.PROSPECT]}"
    if kinds[ItemKind.FACT_CHANGE]:
        read += f", Fact changes read: {kinds[ItemKind.FACT_CHANGE]}"
    lines = [
        f"{result.client_name}: run of {result.run_date.isoformat()} ({result.status})",
        "",
        read + (f" ({tally})" if tally else ""),
    ]
    if result.decisions:
        lines += [
            "",
            *_table(
                ("Item", "Subject", "Outcome", "Rule", "Reason"),
                [(_item(d), d.subject, d.outcome, d.rule, d.reason) for d in result.decisions],
            ),
        ]
    return "\n".join(lines) + "\n"


def _item(decision: Decision) -> str:
    """What a decision is about, as a person reads it: a Prospect or a Fact change by its
    identifier, a Draft by its number."""
    if decision.item_kind is ItemKind.DRAFT:
        return f"Draft {decision.item_id}"
    return decision.item_id


def render_queue(drafts: Sequence[Draft]) -> str:
    """The Approval queue: each Draft with its Thread, recipient, subject, Facts used and text."""
    if not drafts:
        return "The Approval queue is empty.\n"
    lines = [f"Approval queue: {len(drafts)} Draft{'' if len(drafts) == 1 else 's'}"]
    for draft in drafts:
        lines += [
            "",
            "-" * 72,
            f"Draft {draft.id}  Thread {draft.thread}  {draft.business}",
            f"To: {draft.recipient}",
            f"Subject: {draft.subject}",
            f"Facts used: {', '.join(draft.facts_used) or '(none)'}",
            "",
            draft.text,
        ]
    return "\n".join(lines) + "\n"


def render_approved(entries: Sequence[OutboxEntry]) -> str:
    """One line per approved Draft: written to the Outbox file, and sent nowhere."""
    return "".join(
        f"Approved Draft {entry.draft_id} (Thread {entry.thread}, {entry.business}) "
        f"to {entry.recipient}: written to the Outbox at {entry.approved_at.isoformat()}.\n"
        for entry in entries
    )


def render_outbox(entries: Sequence[OutboxEntry]) -> str:
    """The Outbox: every approved email in the order approved. Nothing is sent from it."""
    if not entries:
        return "The Outbox is empty: no Draft has been approved.\n"
    count = f"{len(entries)} approved email{'' if len(entries) == 1 else 's'}"
    lines = [f"Outbox: {count}, in the order approved. Nothing is sent from here.", ""]
    lines += _table(
        ("Approved at", "Draft", "Thread", "To", "Subject"),
        [
            (
                entry.approved_at.isoformat(),
                str(entry.draft_id),
                entry.thread,
                entry.recipient,
                entry.subject,
            )
            for entry in entries
        ],
    )
    return "\n".join(lines) + "\n"


def render_thread(thread: Thread) -> str:
    """A Business's Thread: its state, then each message in order."""
    business = thread.business
    lines = [f"Thread {business.thread}: {business.name} ({business.domain}), {business.state}"]
    if not thread.messages:
        lines += ["", "No messages yet: nothing in this Thread has been approved."]
    for message in thread.messages:
        lines += [
            "",
            "-" * 72,
            f"{message.at.isoformat()}  {_MESSAGE_KINDS[message.kind]}",
            f"Subject: {message.subject}",
            "",
            message.text,
        ]
    return "\n".join(lines) + "\n"


_MESSAGE_KINDS = {MessageKind.EMAIL: "Email approved and written to the Outbox"}


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    widths = [max(len(row[i]) for row in [header, *rows]) for i in range(len(header) - 1)]
    return [
        "  ".join([*(cell.ljust(width) for cell, width in zip(row, widths, strict=False)), row[-1]])
        for row in [header, *rows]
    ]
