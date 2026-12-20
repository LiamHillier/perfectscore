"""What the command line prints: the run report, the run log and the Approval queue."""

import math
from collections import Counter
from collections.abc import Mapping, Sequence

from outreach.core import RunResult
from outreach.domain import Draft, ItemKind, Outcome, RoleUsage, Run


def render_run_report(result: RunResult) -> str:
    """Every decision of a run, one line each with its outcome, rule and reason, then the
    run's figures: what it read, its counts by outcome, and what each role cost."""
    lines = [f"{result.client_name}: run of {result.run_date.isoformat()} ({result.status})"]
    if result.decisions:
        lines += [
            "",
            *_table(
                ("Prospect", "Business", "Outcome", "Rule", "Reason"),
                [(d.item_id, d.subject, d.outcome, d.rule, d.reason) for d in result.decisions],
            ),
        ]
    read = Counter(decision.item_kind for decision in result.decisions)
    outcomes = Counter(decision.outcome for decision in result.decisions)
    lines += ["", *_figures(read[ItemKind.PROSPECT], read[ItemKind.REPLY], outcomes, result.usage)]
    return "\n".join(lines) + "\n"


def render_runs(runs: Sequence[Run]) -> str:
    """The run log: every run, oldest first, with its status and figures."""
    if not runs:
        return "There are no runs yet.\n"
    blocks = [f"Runs: {len(runs)}"]
    for run in runs:
        lines = [f"Run {run.run_id}  {run.run_date.isoformat()}  {run.status}"]
        if run.alert is not None:
            lines += [
                f"Alert: {run.alert.path}: {run.alert.cause}",
                f"Alert file: {run.alert.file}",
            ]
        lines += _figures(run.prospects_read, run.replies_read, run.outcomes, run.usage)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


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


def _figures(
    prospects_read: int,
    replies_read: int,
    outcomes: Mapping[Outcome, int],
    usage: Sequence[RoleUsage],
) -> list[str]:
    """What a run read, its counts by outcome, and each role's calls, tokens and cost."""
    lines = [f"Read: {_count(prospects_read, 'Prospect')}, {_count(replies_read, 'reply')}"]
    tally = ", ".join(
        f"{outcome} {outcomes[outcome]}" for outcome in Outcome if outcomes.get(outcome)
    )
    if tally:
        lines.append(f"Outcomes: {tally}")
    if usage:
        rows = [
            _spend(
                str(u.role).capitalize(),
                u.model,
                (u.calls, u.input_tokens, u.output_tokens),
                u.cost_usd,
            )
            for u in usage
        ]
        total = _spend(
            "Total",
            "",
            (
                sum(u.calls for u in usage),
                sum(u.input_tokens for u in usage),
                sum(u.output_tokens for u in usage),
            ),
            math.fsum(u.cost_usd for u in usage),
        )
        lines += _table(
            ("Role", "Model", "Calls", "Tokens in", "Tokens out", "Cost"),
            [*rows, total],
            numeric_from=2,
        )
    return lines


def _count(number: int, noun: str) -> str:
    plural = noun[:-1] + "ies" if noun.endswith("y") else noun + "s"
    return f"{number} {noun if number == 1 else plural}"


def _spend(label: str, model: str, counts: tuple[int, int, int], cost_usd: float) -> list[str]:
    """One row of the cost table: the calls, tokens in and tokens out, then the cost."""
    return [label, model, *(f"{count:,}" for count in counts), f"${cost_usd:,.4f}"]


def _table(
    header: Sequence[str], rows: Sequence[Sequence[str]], *, numeric_from: int | None = None
) -> list[str]:
    """Columns padded to line up. Columns from ``numeric_from`` on are aligned right."""
    first_numeric = len(header) if numeric_from is None else numeric_from
    widths = [max(len(row[i]) for row in [header, *rows]) for i in range(len(header))]
    return [
        "  ".join(
            cell.rjust(width) if column >= first_numeric else cell.ljust(width)
            for column, (cell, width) in enumerate(zip(row, widths, strict=True))
        ).rstrip()
        for row in [header, *rows]
    ]
