"""What only the command line prints: what a person's action did, the Outbox, a Thread, and a
run's decisions under a line naming the run. A run's report, the Approval queue, the open
Hand-offs and the run log are the core's (``render_run_report`` and the views it is built from).
"""

from collections.abc import Sequence

from outreach import (
    Decision,
    Draft,
    DraftStatus,
    GuidanceDraft,
    MessageKind,
    OutboxEntry,
    Run,
    Thread,
    render_decisions,
    shown_path,
)


def render_run_decisions(run: Run, decisions: Sequence[Decision]) -> str:
    """A run's decisions in the order made, under a line naming the run, its date and status,
    and why it stopped, if it did."""
    lines = [
        f"Run {run.run_id} of {run.run_date.isoformat()} ({run.status}): "
        f"{_count(len(decisions), 'decision')}"
    ]
    if run.alert is not None:
        lines.append(f"Stopped: {shown_path(run.alert.path)}: {run.alert.cause}")
    if decisions:
        lines += ["", render_decisions(decisions).rstrip("\n")]
    return "\n".join(lines) + "\n"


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
    lines = [
        f"Outbox: {_count(len(entries), 'approved email')}, in the order approved. "
        "Nothing is sent from here."
    ]
    for entry in entries:
        lines += [
            "",
            f"Draft {entry.draft_id}  Thread {entry.thread}  {entry.business}",
            f"Approved at: {entry.approved_at.isoformat()}",
            f"To: {entry.recipient}",
            f"Subject: {entry.subject}",
        ]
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
        if draft is not None and draft.edited_at is not None:
            lines.append(
                f"Edited by a person at {draft.edited_at.isoformat()} before approval; the code "
                "checks passed on the edit."
            )
        lines += ["", message.text]
    return "\n".join(lines) + "\n"


_MESSAGE_KINDS = {
    MessageKind.EMAIL: "Email approved and written to the Outbox",
    MessageKind.REPLY: "Reply received",
}


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"
