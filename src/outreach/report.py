"""The run report: the text a run prints."""

from collections import Counter
from collections.abc import Sequence

from outreach.core import RunResult
from outreach.domain import Outcome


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


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    widths = [max(len(row[i]) for row in [header, *rows]) for i in range(len(header) - 1)]
    return [
        "  ".join([*(cell.ljust(width) for cell, width in zip(row, widths, strict=False)), row[-1]])
        for row in [header, *rows]
    ]
