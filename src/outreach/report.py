"""What the command line prints: the run report, the run log, the Approval queue, approvals,
the Outbox, a Thread and the Hand-offs. A run's report is saved as a file as well."""

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from outreach.client import write_report
from outreach.core import GuidanceDraft, RunResult, list_handoffs, list_queue
from outreach.domain import (
    Decision,
    Draft,
    DraftStatus,
    HandOff,
    ItemKind,
    MessageKind,
    OutboxEntry,
    Outcome,
    RoleUsage,
    Run,
    Thread,
)


@dataclass(frozen=True)
class RunReport:
    """A run's report, as printed, and the file it is saved in."""

    text: str
    #: None when the date had nothing new: no run was logged, so nothing is saved.
    file: Path | None


def write_run_report(client_folder: Path, result: RunResult) -> RunReport:
    """The report of a run, with the Approval queue and the open Hand-offs as the run left
    them, saved in the Client's reports folder, one file per run."""
    if result.run_id is None:
        return RunReport(render_run_report(result), None)
    if result.alert is not None:
        text = render_run_report(result)
    else:
        text = render_run_report(result, list_queue(client_folder), list_handoffs(client_folder))
    return RunReport(text, write_report(client_folder, result.run_id, result.run_date, text))


def render_run_report(
    result: RunResult, queue: Sequence[Draft] = (), handoffs: Sequence[HandOff] = ()
) -> str:
    """Every decision of a run, one line each with its outcome, rule and reason (the replies
    first, as the run reads them first, then the Prospects); then ``queue`` and ``handoffs``,
    the Approval queue and the open Hand-offs as the run left them; then the run's figures:
    what it read, its counts by outcome, and what each role cost.

    A stopped run's report is its alert: it read and changed nothing else."""
    if result.nothing_new:
        return (
            f"{result.client_name}: run of {result.run_date.isoformat()}: nothing new\n"
            "Every item for this date has already been processed. Nothing was changed.\n"
        )
    lines = [f"{result.client_name}: run of {result.run_date.isoformat()} ({result.status})"]
    if result.alert is not None:
        lines += [
            "",
            f"Stopped before drafting anything: {result.alert.path}: {result.alert.cause}",
            f"Alert written to {result.alert.file}",
            "No model was asked and nothing else was read or changed: memory, the Approval "
            "queue, the Hand-offs and the Outbox are as the run before it left them.",
        ]
        return "\n".join(lines) + "\n"
    if result.decisions:
        lines += [
            "",
            *_table(
                ("Item", "Subject", "Outcome", "Rule", "Reason"),
                [(_item(d), d.subject, d.outcome, d.rule, d.reason) for d in result.decisions],
            ),
        ]
    lines += ["", render_queue(queue).rstrip("\n"), "", render_handoffs(handoffs).rstrip("\n")]
    read = Counter(decision.item_kind for decision in result.decisions)
    outcomes = Counter(decision.outcome for decision in result.decisions)
    lines += ["", *_figures(read[ItemKind.PROSPECT], read[ItemKind.REPLY], outcomes, result.usage)]
    return "\n".join(lines) + "\n"


def _item(decision: Decision) -> str:
    """What a decision is about, as a person reads it: a Prospect or a Fact change by its
    identifier, a Draft by its number."""
    if decision.item_kind is ItemKind.DRAFT:
        return f"Draft {decision.item_id}"
    return decision.item_id


def render_runs(runs: Sequence[Run], outside_runs: Sequence[RoleUsage] = ()) -> str:
    """The run log: every run, oldest first, with its status and figures, then, on a line of its
    own, the total cost of the Drafts written outside runs (from Guidance), if there were any."""
    blocks = [f"Runs: {len(runs)}" if runs else "There are no runs yet."]
    for run in runs:
        lines = [f"Run {run.run_id}  {run.run_date.isoformat()}  {run.status}"]
        if run.alert is not None:
            lines += [
                f"Alert: {run.alert.path}: {run.alert.cause}",
                f"Alert file: {run.alert.file}",
            ]
        lines += _figures(run.prospects_read, run.replies_read, run.outcomes, run.usage)
        blocks.append("\n".join(lines))
    if outside_runs:
        blocks.append(
            "Outside runs (Drafts from Guidance): "
            f"{_count(sum(u.calls for u in outside_runs), 'call')}, "
            f"{sum(u.input_tokens for u in outside_runs):,} tokens in, "
            f"{sum(u.output_tokens for u in outside_runs):,} tokens out, "
            f"${math.fsum(u.cost_usd for u in outside_runs):,.4f}"
        )
    return "\n\n".join(blocks) + "\n"


def render_queue(drafts: Sequence[Draft]) -> str:
    """The Approval queue: each Draft with its Thread, recipient, subject, Facts used, the
    questions a reply answers, the Guidance it was written from, which came from a person and not
    the Fact sheet, and its text."""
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
            *(
                [f"Answers: {'; '.join(answer.summary for answer in draft.answers)}"]
                if draft.answers
                else []
            ),
            *(
                f"Guidance on Hand-off {given.handoff_id}, from a person: {given.text}"
                for given in draft.guidance
            ),
            *_edited(draft),
            "",
            draft.text,
        ]
        if draft.writer_text is not None:
            lines += ["", "The Writer's version, kept as it wrote it:", "", draft.writer_text]
    return "\n".join(lines) + "\n"


def _edited(draft: Draft) -> list[str]:
    """The line saying a person edited a Draft, and what its checks then apply to. None for a
    Draft as the Writer wrote it."""
    if draft.edited_at is None:
        return []
    return [
        f"Edited by a person at {draft.edited_at.isoformat()}. The code checks passed on the "
        "edit; the Reviewer passed the Writer's version and was not asked again."
    ]


def render_edited(draft: Draft) -> str:
    """One line for a Draft a person has just edited: it still waits for approval."""
    return (
        f"Edited Draft {draft.id} (Thread {draft.thread}, {draft.business}): the code checks "
        "passed on the edit, and the Writer's version is kept. It waits in the Approval queue.\n"
    )


def render_guidance_draft(handoff_id: int, result: GuidanceDraft) -> str:
    """What drafting from a Hand-off's Guidance did: the Draft queued, and any it replaced; or
    why it failed its checks, with the Hand-off left open."""
    draft = result.draft
    where = f"Thread {draft.thread}, {draft.business}"
    if draft.status is DraftStatus.FAILED:
        failed = "; ".join(
            f"{check.name}: {check.reason}" for check in draft.checks if not check.passed
        )
        return (
            f"Draft {draft.id} ({where}), written from the Guidance on Hand-off {handoff_id}, "
            f"failed its checks: {failed}. Nothing was queued or replaced, and Hand-off "
            f"{handoff_id} stays open: draft again with different Guidance, or resolve it.\n"
        )
    lines = [
        f"Drafted Draft {draft.id} ({where}) from the Guidance on Hand-off {handoff_id}. It "
        "waits in the Approval queue; approving it resolves the Hand-off."
    ]
    if result.replaced is not None:
        lines.append(
            f"Draft {result.replaced.id} is withdrawn: {result.replaced.withdrawn_reason}."
        )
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
    drafts = {written.draft.id: written.draft for written in thread.drafts}
    for message in thread.messages:
        draft = drafts.get(message.draft_id) if message.draft_id is not None else None
        lines += ["", "-" * 72, f"{message.at.isoformat()}  {_MESSAGE_KINDS[message.kind]}"]
        if message.subject is not None:
            lines.append(f"Subject: {message.subject}")
        if draft is not None:
            lines += _edited(draft)
        lines += ["", message.text]
    return "\n".join(lines) + "\n"


_MESSAGE_KINDS = {
    MessageKind.EMAIL: "Email approved and written to the Outbox",
    MessageKind.REPLY: "Reply received",
}


def render_handoffs(handoffs: Sequence[HandOff]) -> str:
    """The open Hand-offs: each with its Thread, cause (with its Hand-off topic, if any) and
    one-line summary, the words an uncovered question was asked in, and the failed Draft it
    carries in full, with every check's result."""
    if not handoffs:
        return "There are no open Hand-offs.\n"
    lines = [f"{len(handoffs)} open Hand-off{'' if len(handoffs) == 1 else 's'}"]
    for handoff in handoffs:
        lines += [
            "",
            "-" * 72,
            f"Hand-off {handoff.id}  Thread {handoff.thread}  {handoff.business}",
            f"Cause: {handoff.cause}"
            + (f" ({topic})" if (topic := handoff.question and handoff.question.topic) else ""),
            f"Summary: {handoff.summary}",
        ]
        if handoff.question is not None:
            lines.append(f'Asked as: "{handoff.question.quote}"')
        if handoff.guidance is not None:
            lines.append(f"Guidance: {handoff.guidance}")
        if (answer := handoff.guidance_draft) is not None:
            lines.append(
                f"Draft {answer.id} from it failed: {handoff.guidance_failure}"
                if handoff.guidance_failure is not None
                else f"Draft {answer.id} from it: {answer.status}"
            )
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
