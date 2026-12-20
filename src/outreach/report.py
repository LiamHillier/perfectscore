"""What the command line prints: the run report, the Approval queue and the Hand-offs."""

from collections import Counter
from collections.abc import Sequence

from outreach.core import RunResult
from outreach.domain import Draft, HandOff, Outcome


def render_run_report(result: RunResult) -> str:
    """Every decision of a run, one line each, with its outcome, rule and reason."""
    counts = Counter(decision.outcome for decision in result.decisions)
    tally = ", ".join(f"{outcome} {counts[outcome]}" for outcome in Outcome if counts[outcome])
    lines = [
        f"{result.client_name}: run of {result.run_date.isoformat()} ({result.status})",
        "",
        f"Prospects read: {len(result.decisions)}" + (f" ({tally})" if tally else ""),
    ]
    if result.decisions:
        lines += [
            "",
            *_table(
                ("Prospect", "Business", "Outcome", "Rule", "Reason"),
                [(d.item_id, d.subject, d.outcome, d.rule, d.reason) for d in result.decisions],
            ),
        ]
    return "\n".join(lines) + "\n"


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


def render_handoffs(handoffs: Sequence[HandOff]) -> str:
    """The open Hand-offs: each with its Thread, cause and one-line summary, and the failed
    Draft it carries in full, with every check's result."""
    if not handoffs:
        return "There are no open Hand-offs.\n"
    lines = [f"{len(handoffs)} open Hand-off{'' if len(handoffs) == 1 else 's'}"]
    for handoff in handoffs:
        lines += [
            "",
            "-" * 72,
            f"Hand-off {handoff.id}  Thread {handoff.thread}  {handoff.business}",
            f"Cause: {handoff.cause}",
            f"Summary: {handoff.summary}",
        ]
        if (draft := handoff.draft) is not None:
            lines += [
                "",
                f"Failed Draft {draft.id}",
                f"To: {draft.recipient}",
                f"Subject: {draft.subject}",
                *(
                    f"  {'passed' if check.passed else 'FAILED'}  {check.name}: {check.reason}"
                    for check in draft.checks
                ),
                "",
                draft.text,
            ]
    return "\n".join(lines) + "\n"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    widths = [max(len(row[i]) for row in [header, *rows]) for i in range(len(header) - 1)]
    return [
        "  ".join([*(cell.ljust(width) for cell, width in zip(row, widths, strict=False)), row[-1]])
        for row in [header, *rows]
    ]
