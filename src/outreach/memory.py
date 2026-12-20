"""Memory: every database read and write. One SQLite file per Client, inside its folder.

The schema is created on open. There is no migrations tool: a table a later version
adds is created with ``IF NOT EXISTS``.
"""

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path

from outreach.domain import (
    Alert,
    Business,
    BusinessState,
    CheckResult,
    Decision,
    Draft,
    DraftStatus,
    HandOff,
    HandOffCause,
    HandOffStatus,
    ItemKind,
    Message,
    MessageKind,
    OutboxEntry,
    Outcome,
    Prospect,
    RoleUsage,
    RuleFailure,
    Run,
    RunStatus,
    Thread,
    ThreadDraft,
    ThreadProspect,
    ThreadSummary,
)
from outreach.model import Role

DATABASE_FILE = "memory.sqlite3"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    run_date TEXT NOT NULL,
    status TEXT NOT NULL
);

-- Every Prospect read, keyed by run date and its identifier, in list order (rowid).
CREATE TABLE IF NOT EXISTS prospects (
    run_date TEXT NOT NULL,
    prospect_id TEXT NOT NULL,
    domain TEXT,                -- lower-cased email domain: the Business. NULL without one
    fields TEXT NOT NULL,       -- JSON object: field name -> value, as the Client maps them
    PRIMARY KEY (run_date, prospect_id)
);

-- One row per item per run, in the order decided (id).
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs (id),
    item_kind TEXT NOT NULL,
    item_id TEXT NOT NULL,
    subject TEXT NOT NULL,
    outcome TEXT NOT NULL,
    rule TEXT NOT NULL,
    reason TEXT NOT NULL,
    failures TEXT NOT NULL,     -- JSON list of {"rule", "reason"}, in the order checked
    UNIQUE (run_id, item_kind, item_id)
);

-- What each role's calls in a run cost, with the model that answered, in role order (rowid).
CREATE TABLE IF NOT EXISTS run_usage (
    run_id INTEGER NOT NULL REFERENCES runs (id),
    role TEXT NOT NULL,
    model TEXT NOT NULL,
    calls INTEGER NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cost_usd REAL NOT NULL,     -- US dollars
    PRIMARY KEY (run_id, role, model)
);

-- Why a stopped run stopped: the Client file at fault, the cause, and the alert file written.
CREATE TABLE IF NOT EXISTS alerts (
    run_id INTEGER PRIMARY KEY REFERENCES runs (id),
    path TEXT NOT NULL,
    cause TEXT NOT NULL,
    file TEXT NOT NULL
);

-- Every Business ever drafted for. Its Thread is named by the Prospect first drafted for.
CREATE TABLE IF NOT EXISTS businesses (
    domain TEXT PRIMARY KEY,    -- lower-cased email domain
    name TEXT NOT NULL,
    thread TEXT NOT NULL UNIQUE,
    state TEXT NOT NULL         -- a BusinessState
);

-- Every Draft, in the order written (id).
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY,
    run_id INTEGER REFERENCES runs (id),  -- NULL for a Draft written outside a run
    domain TEXT NOT NULL REFERENCES businesses (domain),
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL,
    text TEXT NOT NULL,
    facts_used TEXT NOT NULL,   -- JSON list of Fact names
    status TEXT NOT NULL,       -- a DraftStatus
    checks TEXT NOT NULL        -- JSON list of {"name", "passed", "reason"}, in the order run
);

-- Every Hand-off, in the order opened (id).
CREATE TABLE IF NOT EXISTS handoffs (
    id INTEGER PRIMARY KEY,
    run_id INTEGER REFERENCES runs (id),  -- NULL for a Hand-off opened outside a run
    item_kind TEXT NOT NULL,    -- the item that caused it, as its decision names it
    item_id TEXT NOT NULL,
    thread TEXT NOT NULL,
    business TEXT NOT NULL,
    cause TEXT NOT NULL,        -- a HandOffCause
    summary TEXT NOT NULL,      -- one line
    draft_id INTEGER REFERENCES drafts (id),  -- the failed Draft it carries, if any
    status TEXT NOT NULL,       -- a HandOffStatus
    note TEXT                   -- written by the person who resolved it
);

-- The key of every item a run has finished with. An item is processed once per run date.
-- A deferred item is not here, so the next run of its date takes it up again.
CREATE TABLE IF NOT EXISTS processed (
    run_date TEXT NOT NULL,
    item_kind TEXT NOT NULL,    -- an ItemKind
    item_id TEXT NOT NULL,
    PRIMARY KEY (run_date, item_kind, item_id)
);

-- Every message in every Thread, in the order it happened (id).
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    domain TEXT NOT NULL REFERENCES businesses (domain),  -- the Business: its Thread
    kind TEXT NOT NULL,         -- a MessageKind
    at TEXT NOT NULL,           -- ISO 8601: for an email, the time of approval
    subject TEXT NOT NULL,
    text TEXT NOT NULL,
    draft_id INTEGER REFERENCES drafts (id)  -- the approved Draft an email was
);

-- Every approved Draft, in the order approved (id). Only approval writes here.
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY,
    draft_id INTEGER NOT NULL UNIQUE REFERENCES drafts (id),
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL,
    text TEXT NOT NULL,
    approved_at TEXT NOT NULL   -- ISO 8601, with the offset it was given
);
"""


_SELECT_DRAFTS = (
    "SELECT d.id, b.thread, b.name, d.recipient, d.subject, d.text, d.facts_used, d.status,"
    " d.checks FROM drafts d JOIN businesses b USING (domain)"
)

_SELECT_HANDOFFS = (
    "SELECT id, run_id, item_kind, item_id, thread, business, cause, summary, draft_id, status,"
    " note FROM handoffs"
)

_SELECT_MESSAGES = "SELECT domain, kind, at, subject, text, draft_id FROM messages"


def _message(kind: str, at: str, subject: str, text: str, draft_id: int | None) -> Message:
    return Message(MessageKind(kind), datetime.fromisoformat(at), subject, text, draft_id)


@contextmanager
def open_memory(client_folder: Path) -> Iterator[Memory]:
    """Open the Client's memory, creating it on first use. Closed on leaving the block."""
    path = client_folder / DATABASE_FILE
    with closing(sqlite3.connect(path, autocommit=True)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(_SCHEMA)
        yield Memory(connection)


class Memory:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._db = connection

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Everything written inside the block is kept together, or not at all."""
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def add_run(self, run_date: date, status: RunStatus) -> int:
        cursor = self._db.execute(
            "INSERT INTO runs (run_date, status) VALUES (?, ?)", (run_date.isoformat(), status)
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def add_usage(self, run_id: int, usage: Sequence[RoleUsage]) -> None:
        self._db.executemany(
            "INSERT INTO run_usage (run_id, role, model, calls, input_tokens, output_tokens,"
            " cost_usd) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    run_id,
                    role.role,
                    role.model,
                    role.calls,
                    role.input_tokens,
                    role.output_tokens,
                    role.cost_usd,
                )
                for role in usage
            ],
        )

    def add_alert(self, run_id: int, alert: Alert) -> None:
        self._db.execute(
            "INSERT INTO alerts (run_id, path, cause, file) VALUES (?, ?, ?, ?)",
            (run_id, str(alert.path), alert.cause, str(alert.file)),
        )

    def add_prospects(self, run_date: date, prospects: Sequence[Prospect]) -> None:
        """Remember the Prospects read. One already remembered (a deferred one) is kept as is."""
        self._db.executemany(
            "INSERT OR IGNORE INTO prospects (run_date, prospect_id, domain, fields)"
            " VALUES (?, ?, ?, ?)",
            [
                (run_date.isoformat(), prospect.id, prospect.domain, json.dumps(prospect.fields))
                for prospect in prospects
            ],
        )

    def add_decisions(self, run_id: int, decisions: Sequence[Decision]) -> None:
        self._db.executemany(
            "INSERT INTO decisions (run_id, item_kind, item_id, subject, outcome, rule, reason,"
            " failures) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    run_id,
                    decision.item_kind,
                    decision.item_id,
                    decision.subject,
                    decision.outcome,
                    decision.rule,
                    decision.reason,
                    json.dumps([{"rule": f.rule, "reason": f.reason} for f in decision.failures]),
                )
                for decision in decisions
            ],
        )

    def mark_processed(self, run_date: date, kind: ItemKind, item_ids: Iterable[str]) -> None:
        self._db.executemany(
            "INSERT INTO processed (run_date, item_kind, item_id) VALUES (?, ?, ?)",
            [(run_date.isoformat(), kind, item_id) for item_id in item_ids],
        )

    def processed(self, run_date: date, kind: ItemKind) -> set[str]:
        """The identifiers of the items of a kind a run of the date has finished with."""
        rows = self._db.execute(
            "SELECT item_id FROM processed WHERE run_date = ? AND item_kind = ?",
            (run_date.isoformat(), kind),
        )
        return {item_id for (item_id,) in rows}

    def add_first_email(
        self,
        run_id: int,
        prospect: Prospect,
        subject: str,
        text: str,
        facts_used: Sequence[str],
        checks: Sequence[CheckResult],
        status: DraftStatus,
    ) -> int:
        """Add a first email to a Prospect's Business, queued or failed, with every check's
        result. Either way the Business is Claimed."""
        self._db.execute(
            "INSERT INTO businesses (domain, name, thread, state) VALUES (?, ?, ?, ?)",
            (prospect.domain, prospect.business_name, prospect.id, BusinessState.CLAIMED),
        )
        cursor = self._db.execute(
            "INSERT INTO drafts (run_id, domain, recipient, subject, text, facts_used, status,"
            " checks) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                prospect.domain,
                prospect.email,
                subject,
                text,
                json.dumps(list(facts_used)),
                status,
                json.dumps([asdict(check) for check in checks]),
            ),
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def add_handoff(
        self,
        run_id: int | None,
        item_kind: ItemKind,
        item_id: str,
        thread: str,
        business: str,
        cause: HandOffCause,
        summary: str,
        draft_id: int | None = None,
    ) -> int:
        """Open a Hand-off."""
        cursor = self._db.execute(
            "INSERT INTO handoffs (run_id, item_kind, item_id, thread, business, cause, summary,"
            " draft_id, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                item_kind,
                item_id,
                thread,
                business,
                cause,
                summary,
                draft_id,
                HandOffStatus.OPEN,
            ),
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def draft_status(self, draft_id: int) -> tuple[DraftStatus, Business] | None:
        """A Draft's status and its Business. None when there is no such Draft."""
        row = self._db.execute(
            "SELECT d.status, b.domain, b.name, b.thread, b.state"
            " FROM drafts d JOIN businesses b USING (domain) WHERE d.id = ?",
            (draft_id,),
        ).fetchone()
        if row is None:
            return None
        status, domain, name, thread, state = row
        return DraftStatus(status), Business(domain, name, thread, BusinessState(state))

    def approve(self, draft_id: int, approved_at: datetime) -> OutboxEntry:
        """Mark a Draft approved, append it to its Thread, mark its Business Contacted and
        record its Outbox entry. The caller checks that it may be, inside a transaction."""
        domain, thread, business, recipient, subject, text = self._db.execute(
            "SELECT b.domain, b.thread, b.name, d.recipient, d.subject, d.text"
            " FROM drafts d JOIN businesses b USING (domain) WHERE d.id = ?",
            (draft_id,),
        ).fetchone()
        at = approved_at.isoformat()
        self._db.execute(
            "UPDATE drafts SET status = ? WHERE id = ?", (DraftStatus.APPROVED, draft_id)
        )
        self._db.execute(
            "INSERT INTO messages (domain, kind, at, subject, text, draft_id)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (domain, MessageKind.EMAIL, at, subject, text, draft_id),
        )
        self._db.execute(
            "UPDATE businesses SET state = ? WHERE domain = ?",
            (BusinessState.CONTACTED, domain),
        )
        self._db.execute(
            "INSERT INTO outbox (draft_id, recipient, subject, text, approved_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (draft_id, recipient, subject, text, at),
        )
        return OutboxEntry(
            draft_id=draft_id,
            thread=thread,
            business=business,
            recipient=recipient,
            subject=subject,
            text=text,
            approved_at=approved_at,
        )

    def reject(self, draft_id: int) -> None:
        """Mark a Draft rejected. Its Business keeps its record, so it is never redrafted."""
        self._db.execute(
            "UPDATE drafts SET status = ? WHERE id = ?", (DraftStatus.REJECTED, draft_id)
        )

    def thread(self, thread: str) -> Thread | None:
        """A Thread, by its name, with its messages, Drafts and Prospects, each in order.
        None when there is no such Thread."""
        row = self._db.execute(
            "SELECT domain, name, thread, state FROM businesses WHERE thread = ?", (thread,)
        ).fetchone()
        if row is None:
            return None
        domain, name, thread, state = row
        messages = self._db.execute(
            f"{_SELECT_MESSAGES} WHERE domain = ? ORDER BY id", (domain,)
        ).fetchall()
        origins = self._draft_origins(domain)
        return Thread(
            business=Business(domain, name, thread, BusinessState(state)),
            messages=tuple(_message(*message) for (_, *message) in messages),
            drafts=tuple(
                ThreadDraft(draft, *origins[draft.id])
                for draft in self._drafts("WHERE d.domain = ? ORDER BY d.id", (domain,))
            ),
            prospects=self._thread_prospects(domain),
        )

    def threads(self) -> list[ThreadSummary]:
        """One row per Business with at least one message or a queued Draft, in the order the
        Businesses were first drafted for."""
        waiting = {draft.thread: draft for draft in self.queue()}
        counts: Counter[str] = Counter()
        latest: dict[str, Message] = {}
        for domain, *message in self._db.execute(f"{_SELECT_MESSAGES} ORDER BY id"):
            counts[domain] += 1
            latest[domain] = _message(*message)
        rows = self._db.execute("SELECT domain, name, thread, state FROM businesses ORDER BY rowid")
        return [
            ThreadSummary(
                business=Business(domain, name, thread, BusinessState(state)),
                waiting_draft=waiting.get(thread),
                message_count=counts[domain],
                last_message=latest.get(domain),
            )
            for domain, name, thread, state in rows
            if counts[domain] or thread in waiting
        ]

    def _draft_origins(self, domain: str) -> dict[int, tuple[date | None, str | None]]:
        """Draft id -> the date of the run that wrote it, and the one-line reason of the
        decision on a Prospect of the Business that drafted it in that run."""
        rows = self._db.execute(
            "SELECT d.id, r.run_date, (SELECT dec.reason FROM decisions dec"
            "  JOIN prospects p ON p.run_date = r.run_date AND p.prospect_id = dec.item_id"
            "  WHERE dec.run_id = d.run_id AND dec.item_kind = ? AND dec.outcome = ?"
            "  AND p.domain = d.domain ORDER BY dec.id LIMIT 1)"
            " FROM drafts d LEFT JOIN runs r ON r.id = d.run_id WHERE d.domain = ?",
            (ItemKind.PROSPECT, Outcome.DRAFT, domain),
        )
        return {
            draft_id: (None if run_date is None else date.fromisoformat(run_date), reason)
            for draft_id, run_date, reason in rows
        }

    def _thread_prospects(self, domain: str) -> tuple[ThreadProspect, ...]:
        """Every Prospect of a Business in the order read, each with the last decision on it."""
        rows = self._db.execute(
            "SELECT p.run_date, p.fields, dec.item_kind, dec.item_id, dec.subject, dec.outcome,"
            " dec.rule, dec.reason, dec.failures FROM prospects p"
            " JOIN runs r ON r.run_date = p.run_date"
            " JOIN decisions dec ON dec.run_id = r.id AND dec.item_kind = ?"
            " AND dec.item_id = p.prospect_id"
            " WHERE p.domain = ? ORDER BY p.rowid, dec.id",
            (ItemKind.PROSPECT, domain),
        )
        found: dict[tuple[str, str], ThreadProspect] = {}
        for run_date, fields, kind, item_id, subject, outcome, rule, reason, failures in rows:
            found[run_date, item_id] = ThreadProspect(
                prospect=Prospect(json.loads(fields)),
                run_date=date.fromisoformat(run_date),
                decision=Decision(
                    item_kind=ItemKind(kind),
                    item_id=item_id,
                    subject=subject,
                    outcome=Outcome(outcome),
                    rule=rule,
                    reason=reason,
                    failures=tuple(RuleFailure(**failure) for failure in json.loads(failures)),
                ),
            )
        return tuple(found.values())

    def outbox(self) -> list[OutboxEntry]:
        """Every Outbox entry, in the order approved."""
        rows = self._db.execute(
            "SELECT o.draft_id, b.thread, b.name, o.recipient, o.subject, o.text, o.approved_at"
            " FROM outbox o JOIN drafts d ON d.id = o.draft_id JOIN businesses b USING (domain)"
            " ORDER BY o.id"
        )
        return [
            OutboxEntry(
                draft_id=draft_id,
                thread=thread,
                business=name,
                recipient=recipient,
                subject=subject,
                text=text,
                approved_at=datetime.fromisoformat(approved_at),
            )
            for draft_id, thread, name, recipient, subject, text, approved_at in rows
        ]

    def businesses(self) -> dict[str, Business]:
        """Every Business drafted for, by domain."""
        rows = self._db.execute("SELECT domain, name, thread, state FROM businesses")
        return {
            domain: Business(domain, name, thread, BusinessState(state))
            for domain, name, thread, state in rows
        }

    def queue(self) -> list[Draft]:
        """The queued Drafts, oldest first."""
        return self._drafts("WHERE d.status = ? ORDER BY d.id", (DraftStatus.QUEUED,))

    def _drafts(self, where: str, parameters: Sequence[object]) -> list[Draft]:
        """The Drafts a ``where`` clause (fixed text in this module) picks."""
        rows = self._db.execute(f"{_SELECT_DRAFTS} {where}", parameters)
        return [
            Draft(
                id=id_,
                thread=thread,
                business=name,
                recipient=recipient,
                subject=subject,
                text=text,
                facts_used=tuple(json.loads(facts_used)),
                status=DraftStatus(status),
                checks=tuple(CheckResult(**check) for check in json.loads(checks)),
            )
            for id_, thread, name, recipient, subject, text, facts_used, status, checks in rows
        ]

    def handoffs(self, status: HandOffStatus) -> list[HandOff]:
        """The Hand-offs in a status, oldest first, each with any failed Draft it carries."""
        return self._handoffs("WHERE status = ? ORDER BY id", (status,))

    def handoff(self, handoff_id: int) -> HandOff | None:
        found = self._handoffs("WHERE id = ?", (handoff_id,))
        return found[0] if found else None

    def resolve_handoff(self, handoff_id: int, note: str) -> None:
        self._db.execute(
            "UPDATE handoffs SET status = ?, note = ? WHERE id = ?",
            (HandOffStatus.RESOLVED, note, handoff_id),
        )

    def _handoffs(self, where: str, parameters: Sequence[object]) -> list[HandOff]:
        """The Hand-offs a ``where`` clause (fixed text in this module) picks."""
        rows = self._db.execute(f"{_SELECT_HANDOFFS} {where}", parameters)
        return [self._handoff(*row) for row in rows.fetchall()]

    def _handoff(
        self,
        id_: int,
        run_id: int | None,
        item_kind: str,
        item_id: str,
        thread: str,
        business: str,
        cause: str,
        summary: str,
        draft_id: int | None,
        status: str,
        note: str | None,
    ) -> HandOff:
        return HandOff(
            id=id_,
            thread=thread,
            business=business,
            cause=HandOffCause(cause),
            summary=summary,
            status=HandOffStatus(status),
            run_id=run_id,
            item_kind=ItemKind(item_kind),
            item_id=item_id,
            draft=None if draft_id is None else self._draft(draft_id),
            note=note,
        )

    def _draft(self, draft_id: int) -> Draft:
        (draft,) = self._drafts("WHERE d.id = ?", (draft_id,))
        return draft

    def runs(self) -> list[Run]:
        """Every run, oldest first, with its figures: what it read, decided and cost."""
        read: defaultdict[int, Counter[ItemKind]] = defaultdict(Counter)
        outcomes: defaultdict[int, Counter[Outcome]] = defaultdict(Counter)
        counts = self._db.execute(
            "SELECT run_id, item_kind, outcome, COUNT(*) FROM decisions"
            " GROUP BY run_id, item_kind, outcome"
        )
        for run_id, item_kind, outcome, count in counts:
            read[run_id][ItemKind(item_kind)] += count
            outcomes[run_id][Outcome(outcome)] += count
        usage: defaultdict[int, list[RoleUsage]] = defaultdict(list)
        usage_rows = self._db.execute(
            "SELECT run_id, role, model, calls, input_tokens, output_tokens, cost_usd"
            " FROM run_usage ORDER BY rowid"
        )
        for run_id, role, model, calls, input_tokens, output_tokens, cost_usd in usage_rows:
            usage[run_id].append(
                RoleUsage(Role(role), model, calls, input_tokens, output_tokens, cost_usd)
            )
        rows = self._db.execute(
            "SELECT runs.id, runs.run_date, runs.status, alerts.path, alerts.cause, alerts.file"
            " FROM runs LEFT JOIN alerts ON alerts.run_id = runs.id ORDER BY runs.id"
        )
        return [
            Run(
                run_id=run_id,
                run_date=date.fromisoformat(run_date),
                status=RunStatus(status),
                alert=None if path is None else Alert(Path(path), cause, Path(file)),
                prospects_read=read[run_id][ItemKind.PROSPECT],
                replies_read=read[run_id][ItemKind.REPLY],
                outcomes={o: outcomes[run_id][o] for o in Outcome if outcomes[run_id][o]},
                usage=tuple(usage[run_id]),
            )
            for run_id, run_date, status, path, cause, file in rows
        ]

    def prospects(self, run_date: date) -> list[Prospect]:
        rows = self._db.execute(
            "SELECT fields FROM prospects WHERE run_date = ? ORDER BY rowid",
            (run_date.isoformat(),),
        )
        return [Prospect(json.loads(fields)) for (fields,) in rows]

    def decisions(self, run_id: int) -> list[Decision]:
        rows = self._db.execute(
            "SELECT item_kind, item_id, subject, outcome, rule, reason, failures"
            " FROM decisions WHERE run_id = ? ORDER BY id",
            (run_id,),
        )
        return [
            Decision(
                item_kind=ItemKind(item_kind),
                item_id=item_id,
                subject=subject,
                outcome=Outcome(outcome),
                rule=rule,
                reason=reason,
                failures=tuple(RuleFailure(**failure) for failure in json.loads(failures)),
            )
            for item_kind, item_id, subject, outcome, rule, reason, failures in rows
        ]
