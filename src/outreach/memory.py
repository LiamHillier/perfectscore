"""Memory: every database read and write. One SQLite file per Client, inside its folder.

The schema is created on open. There is no migrations tool: a table a later version
adds is created with ``IF NOT EXISTS``, and a column a later version adds is added to an older
file, and filled in, the first time it opens (``_migrate``).

An id reaches memory as a person or an agent gave it, so it may be too large for SQLite to store
(past its 64-bit integers): memory finds nothing by such an id, as by any other id it does not
hold, so a lookup of it says there is no such Draft, Hand-off or run.
"""

import json
import math
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

from outreach.addresses import same_business
from outreach.checks import without_unsubscribe_line
from outreach.domain import (
    Alert,
    Business,
    BusinessState,
    CheckResult,
    Decision,
    Draft,
    DraftKind,
    DraftStatus,
    Fact,
    FactsNoLongerInForce,
    Guidance,
    HandOff,
    HandOffCause,
    HandOffStatus,
    ItemKind,
    Message,
    MessageKind,
    OutboxEntry,
    Outcome,
    Prospect,
    Question,
    Reply,
    RoleUsage,
    RuleFailure,
    Run,
    RunDecision,
    RunStatus,
    Suppression,
    Thread,
    ThreadDraft,
    ThreadProspect,
    ThreadSummary,
    shown_fields,
    thread_key,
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
    checks TEXT NOT NULL,       -- JSON list of {"name", "passed", "reason"}, in the order run
    withdrawn_reason TEXT,      -- why a withdrawn Draft was withdrawn; NULL otherwise
    answers TEXT NOT NULL DEFAULT '[]',  -- JSON list of the Questions a reply answers in order
    kind TEXT NOT NULL          -- a DraftKind, decided once when the Draft entered its Thread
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
    note TEXT,                  -- written by the person who resolved it
    question TEXT               -- JSON: the uncovered Question it carries; NULL if none
);

-- The key of every item a run has finished with, under the date of that run. A Prospect is
-- processed once per run date; a reply once, whichever date's file gives it. A deferred item is
-- not here, so the next run of its date takes it up again.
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
    at TEXT NOT NULL,           -- ISO 8601: for an email, the time of approval; for a reply,
                                -- the time received
    subject TEXT,               -- NULL for a reply: the replies file gives none
    text TEXT NOT NULL,
    draft_id INTEGER REFERENCES drafts (id),  -- the approved Draft an email was; its kind is
                                              -- the Draft's
    reply_id TEXT               -- a reply's identifier, as its decision and Hand-offs name it;
                                -- NULL for an email
);

-- Every Business Suppressed by a Stop, in the order Suppressed (rowid). Never deleted.
CREATE TABLE IF NOT EXISTS suppressions (
    domain TEXT PRIMARY KEY REFERENCES businesses (domain),
    suppressed_on TEXT NOT NULL,  -- the run date of the run that read the Stop
    reply TEXT NOT NULL,          -- the source: the identifier of the reply that asked
    rule TEXT NOT NULL            -- "Stop keyword" or "Stop (Decider)"
);

-- A Stop is permanent (a Guarantee): whatever writes here, a Suppressed Business stays so.
-- A backstop only: the Guarantees in rules.py (contact_refusal) refuse first, with the reason.
CREATE TRIGGER IF NOT EXISTS a_stop_is_permanent
BEFORE UPDATE OF state ON businesses
WHEN OLD.state = 'suppressed' AND NEW.state IS NOT 'suppressed'
BEGIN
    SELECT RAISE(ABORT, 'a Suppressed Business stays Suppressed: a Stop is permanent');
END;

-- A Thread has at most one Draft waiting: whatever adds a Draft, a second queued one is refused.
-- A backstop only: thread_save.py withdraws the Draft waiting before the one that takes its place
-- is added, and refuses a second first, saying which.
CREATE TRIGGER IF NOT EXISTS a_thread_has_one_draft_waiting
BEFORE INSERT ON drafts
WHEN NEW.status = 'queued'
    AND EXISTS (SELECT 1 FROM drafts WHERE domain = NEW.domain AND status = 'queued')
BEGIN
    SELECT RAISE(ABORT, 'a Thread has at most one Draft waiting');
END;

-- The Facts in force each completed run worked from, so every Draft it wrote was written from:
-- every Fact, in Fact sheet order (position).
CREATE TABLE IF NOT EXISTS facts_in_force (
    run_id INTEGER NOT NULL REFERENCES runs (id),
    position INTEGER NOT NULL,
    fact TEXT NOT NULL,
    detail TEXT NOT NULL,
    changed_on TEXT,            -- ISO date of the Fact change that set the detail; NULL if none
    was TEXT,                   -- the detail before that change, word for word
    PRIMARY KEY (run_id, position)
);

-- A person's edit of a queued Draft's text: the latest one. The Writer's text stays in drafts.
CREATE TABLE IF NOT EXISTS draft_edits (
    draft_id INTEGER PRIMARY KEY REFERENCES drafts (id),
    text TEXT NOT NULL,         -- the edited body with the unsubscribe line appended by code
    checks TEXT NOT NULL,       -- JSON list as drafts.checks: the code checks run on the edit,
                                -- then the Reviewer's verdict on the Writer's text
    edited_at TEXT NOT NULL     -- ISO 8601, with the offset it was given
);

-- Every contact with a Business logged from outside the pipeline, such as by another agent
-- through the MCP server. Logging one makes its Business Contacted; nothing is in the Outbox.
CREATE TABLE IF NOT EXISTS contacts (
    domain TEXT PRIMARY KEY REFERENCES businesses (domain),
    summary TEXT NOT NULL,      -- one line: what the contact was
    contacted_at TEXT NOT NULL  -- ISO 8601, with the offset it was given
);

-- Every Guidance a Draft was written from, in the order given (rowid): the Hand-off it was given
-- on and the person's words. A Draft that replaces a waiting one keeps the waiting one's
-- Guidance, so one Guidance can be on more than one Draft; a failed Draft keeps only the Guidance
-- given on the Hand-off it answers. So a Hand-off's latest row is the Guidance last given on it
-- and the latest Draft written from it.
CREATE TABLE IF NOT EXISTS guidance (
    draft_id INTEGER NOT NULL REFERENCES drafts (id),
    handoff_id INTEGER NOT NULL REFERENCES handoffs (id),
    text TEXT NOT NULL,
    failure TEXT,               -- why the Draft written from it failed its checks; NULL otherwise
    PRIMARY KEY (draft_id, handoff_id)
);

-- A Draft written outside a run, from Guidance: when, the run date its Fact sheet was read as at,
-- and the calls, tokens and cost of writing and checking it.
CREATE TABLE IF NOT EXISTS drafts_outside_runs (
    draft_id INTEGER PRIMARY KEY REFERENCES drafts (id),
    written_at TEXT NOT NULL,   -- ISO 8601, with the offset it was given
    facts_as_at TEXT NOT NULL,  -- ISO date
    usage TEXT NOT NULL         -- JSON list of {"role", "model", "calls", "input_tokens",
                                -- "output_tokens", "cost_usd"}, in role order
);

-- The Facts in force a Draft written outside a run was written from, as facts_in_force keeps a
-- run's: every Fact, in Fact sheet order (position). None for one written before they were kept.
CREATE TABLE IF NOT EXISTS facts_outside_runs (
    draft_id INTEGER NOT NULL REFERENCES drafts (id),
    position INTEGER NOT NULL,
    fact TEXT NOT NULL,
    detail TEXT NOT NULL,
    PRIMARY KEY (draft_id, position)
);

-- For each item a run deferred, the role whose call gave no usable answer.
CREATE TABLE IF NOT EXISTS deferred_roles (
    run_id INTEGER NOT NULL REFERENCES runs (id),
    item_kind TEXT NOT NULL,
    item_id TEXT NOT NULL,
    role TEXT NOT NULL,         -- a Role
    PRIMARY KEY (run_id, item_kind, item_id)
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
    "SELECT d.id, b.thread, b.name, d.kind, d.recipient, d.subject, d.text, d.facts_used,"
    " d.status, d.checks, d.withdrawn_reason, e.text, e.checks, e.edited_at, d.answers,"
    " o.written_at, o.usage FROM drafts d JOIN businesses b USING (domain)"
    " LEFT JOIN draft_edits e ON e.draft_id = d.id"
    " LEFT JOIN drafts_outside_runs o ON o.draft_id = d.id"
)

#: Each Hand-off with the Guidance last given on it: the latest row of ``guidance`` for it.
_SELECT_HANDOFFS = (
    "SELECT h.id, h.run_id, h.item_kind, h.item_id, h.thread, h.business, h.cause, h.summary,"
    " h.draft_id, h.status, h.note, h.question, g.text, g.draft_id, g.failure FROM handoffs h"
    " LEFT JOIN guidance g ON g.rowid ="
    " (SELECT rowid FROM guidance WHERE handoff_id = h.id ORDER BY rowid DESC LIMIT 1)"
)

#: Each message with its Business's domain first, an email with its Draft's kind.
_SELECT_MESSAGES = (
    "SELECT m.domain, m.kind, m.at, m.subject, m.text, m.draft_id, d.kind, m.reply_id"
    " FROM messages m LEFT JOIN drafts d ON d.id = m.draft_id"
)

#: Each Business's domain with a reply an approved Draft answered: one it answered a question
#: from, or one whose Hand-off's Guidance it was written from. Takes the approved status twice.
_SELECT_ANSWERED_REPLIES = (
    "SELECT d.domain, json_extract(answer.value, '$.reply') FROM drafts d,"
    " json_each(d.answers) answer WHERE d.status = ?"
    " UNION SELECT d.domain, json_extract(h.question, '$.reply') FROM drafts d"
    " JOIN guidance g ON g.draft_id = d.id JOIN handoffs h ON h.id = g.handoff_id"
    " WHERE d.status = ? AND h.question IS NOT NULL ORDER BY 1, 2"
)


def _question(stored: dict[str, Any]) -> Question:
    """A Question as memory stores it: a JSON object of its fields."""
    return Question(**{**stored, "facts": tuple(stored["facts"])})


def _message(
    kind: str,
    at: str,
    subject: str | None,
    text: str,
    draft_id: int | None,
    draft_kind: str | None,
    reply_id: str | None,
) -> Message:
    return Message(
        kind=MessageKind(kind),
        at=datetime.fromisoformat(at),
        subject=subject,
        text=text,
        draft_id=draft_id,
        draft_kind=None if draft_kind is None else DraftKind(draft_kind),
        reply_id=reply_id,
    )


def _received_at(text: str | None) -> datetime | None:
    """When a reply was received, from the part of its identifier after its Thread: the time as
    the replies file gave it, with " #2" after it for a second reply at the same time."""
    if text is None:
        return None
    try:
        return datetime.fromisoformat(text.split(" #")[0])
    except ValueError:
        return None


def _role_usage(stored: dict[str, Any]) -> RoleUsage:
    """A role's usage as memory stores it: a JSON object of its fields."""
    return RoleUsage(**{**stored, "role": Role(stored["role"])})


def erase_memory(client_folder: Path) -> None:
    """Erase the Client's memory: its database file and any SQLite left beside it. Raises
    OSError when the database file cannot go, such as while another program has it open; then
    nothing is erased."""
    (client_folder / DATABASE_FILE).unlink(missing_ok=True)
    for leftover in client_folder.glob(f"{DATABASE_FILE}-*"):
        leftover.unlink(missing_ok=True)


def dates_decided(client_folder: Path) -> frozenset[date]:
    """Each run date a run has decided from: every run's but a stopped one's, which decided
    nothing. Empty when the Client has no memory, and reading it makes none."""
    if not (client_folder / DATABASE_FILE).is_file():
        return frozenset()
    with open_memory(client_folder) as memory:
        return frozenset(
            run.run_date for run in memory.runs() if run.status is not RunStatus.STOPPED
        )


@contextmanager
def open_memory(client_folder: Path) -> Iterator[Memory]:
    """Open the Client's memory, creating it on first use. Closed on leaving the block."""
    path = client_folder / DATABASE_FILE
    with closing(sqlite3.connect(path, autocommit=True, factory=_Connection)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.create_function("same_business", 2, _same_business, deterministic=True)
        connection.executescript(_SCHEMA)
        _migrate(connection)
        yield Memory(connection)


#: The integers SQLite stores: 64-bit, signed.
_SQLITE_INTEGERS = range(-(2**63), 2**63)


class _Connection(sqlite3.Connection):
    """A connection to memory that binds an integer SQLite cannot store as infinity of the same
    sign, instead of raising OverflowError. No integer memory holds equals it, so a lookup by an
    id out of range finds nothing, and a row that would refer to it breaks its foreign key."""

    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        if isinstance(parameters, Mapping):
            return super().execute(sql, {name: _bound(v) for name, v in parameters.items()})
        return super().execute(sql, [_bound(value) for value in parameters])


def _bound(value: object) -> object:
    if isinstance(value, int) and value not in _SQLITE_INTEGERS:
        return math.inf if value > 0 else -math.inf
    return value


def _same_business(domain: str | None, other: str | None) -> bool:
    """addresses.py's ``same_business``, as SQL asks it: a NULL domain is no Business's."""
    return domain is not None and other is not None and same_business(domain, other)


def _thread_at(domain: str | None, threads: dict[str, str]) -> str | None:
    """The Thread of the Business an email domain is, from Thread by domain: its own, or the one
    of a domain that is the same Business. None without a domain, or when no Business has one."""
    if not domain:
        return None
    return threads.get(domain) or next(
        (thread for known, thread in threads.items() if same_business(known, domain)), None
    )


def _migrate(connection: sqlite3.Connection) -> None:
    """Bring a memory file an earlier version made up to this one, once, the first time it
    opens: the columns it lacks are added and filled in, in one transaction.

    Each Draft's kind is read from its subject: code put "Re: " before every reply's subject,
    and only a reply's. A Follow-up an earlier version wrote is taken for a reply, since nothing
    it stored tells the two apart. Each reply's identifier is the one its run processed it by."""
    if "kind" in _columns(connection, "drafts") and "reply_id" in _columns(connection, "messages"):
        return
    connection.execute("BEGIN IMMEDIATE")
    try:
        if "kind" not in _columns(connection, "drafts"):
            connection.execute(
                f"ALTER TABLE drafts ADD COLUMN kind TEXT NOT NULL DEFAULT '{DraftKind.REPLY}'"
            )
            connection.execute(
                "UPDATE drafts SET kind = ? WHERE substr(subject, 1, 4) != 'Re: '",
                (DraftKind.FIRST_EMAIL,),
            )
        if "reply_id" not in _columns(connection, "messages"):
            connection.execute("ALTER TABLE messages ADD COLUMN reply_id TEXT")
            _name_replies(connection)
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    connection.execute("COMMIT")


def _columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {column for _, column, *_ in connection.execute(f"PRAGMA table_info({table})")}


def _name_replies(connection: sqlite3.Connection) -> None:
    """Give each reply in a memory file an earlier version made the identifier its run processed
    it by: its Thread, a space and the time it was received as the replies file gave it, with
    " #2" after that for a second reply at the same time. Replies are processed and appended to
    their Threads in the same order, so the n-th reply at a time takes the n-th identifier."""
    processed = [
        item_id
        for (item_id,) in connection.execute(
            "SELECT item_id FROM processed WHERE item_kind = ? ORDER BY run_date, rowid",
            (ItemKind.REPLY,),
        )
    ]
    taken: set[int] = set()
    replies = connection.execute(
        "SELECT m.id, b.thread, m.at FROM messages m JOIN businesses b USING (domain)"
        " WHERE m.kind = ? ORDER BY m.id",
        (MessageKind.REPLY,),
    ).fetchall()
    for message_id, thread, at in replies:
        received = datetime.fromisoformat(at)
        for index, item_id in enumerate(processed):
            if (
                index not in taken
                and item_id.startswith(f"{thread} ")
                and _received_at(item_id[len(thread) + 1 :]) == received
            ):
                taken.add(index)
                connection.execute(
                    "UPDATE messages SET reply_id = ? WHERE id = ?", (item_id, message_id)
                )
                break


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

    def has_run(self, run_id: int) -> bool:
        return self._db.execute("SELECT 1 FROM runs WHERE id = ?", (run_id,)).fetchone() is not None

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
        self._db.executemany(
            "INSERT INTO deferred_roles (run_id, item_kind, item_id, role) VALUES (?, ?, ?, ?)",
            [
                (run_id, decision.item_kind, decision.item_id, decision.role)
                for decision in decisions
                if decision.role is not None
            ],
        )

    def add_facts_in_force(self, run_id: int, facts: Sequence[Fact]) -> None:
        self._db.executemany(
            "INSERT INTO facts_in_force (run_id, position, fact, detail, changed_on, was)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    run_id,
                    position,
                    fact.name,
                    fact.detail,
                    None if fact.changed_on is None else fact.changed_on.isoformat(),
                    fact.was,
                )
                for position, fact in enumerate(facts)
            ],
        )

    def facts_in_force(self, run_id: int) -> list[Fact]:
        """The Facts a run worked from, in Fact sheet order. A stopped run has none."""
        rows = self._db.execute(
            "SELECT fact, detail, changed_on, was FROM facts_in_force WHERE run_id = ?"
            " ORDER BY position",
            (run_id,),
        )
        return [
            Fact(
                name=name,
                detail=detail,
                changed_on=None if changed_on is None else date.fromisoformat(changed_on),
                was=was,
            )
            for name, detail, changed_on, was in rows
        ]

    def mark_processed(self, run_date: date, kind: ItemKind, item_ids: Iterable[str]) -> None:
        """Record that a run of the date has finished with these items. An item already marked,
        such as a list's row repeating an earlier row's id, stays marked once."""
        self._db.executemany(
            "INSERT OR IGNORE INTO processed (run_date, item_kind, item_id) VALUES (?, ?, ?)",
            [(run_date.isoformat(), kind, item_id) for item_id in item_ids],
        )

    def processed(self, run_date: date | None, kind: ItemKind) -> set[str]:
        """The identifiers of the items of a kind a run of the date has finished with; with no
        date, a run of any date."""
        rows = self._db.execute(
            "SELECT item_id FROM processed WHERE (?1 IS NULL OR run_date = ?1) AND item_kind = ?2",
            (None if run_date is None else run_date.isoformat(), kind),
        )
        return {item_id for (item_id,) in rows}

    def claim(self, prospect: Prospect) -> Business:
        """Add a Prospect's Business as Claimed, its Thread named by the Prospect: its first Draft
        is being added."""
        assert prospect.domain is not None
        business = Business(
            prospect.domain, prospect.business_name, prospect.id, BusinessState.CLAIMED
        )
        self._db.execute(
            "INSERT INTO businesses (domain, name, thread, state) VALUES (?, ?, ?, ?)",
            (business.domain, business.name, business.thread, business.state),
        )
        return business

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
        question: Question | None = None,
    ) -> int:
        """Open a Hand-off, with the failed Draft or the uncovered question it carries, if any."""
        cursor = self._db.execute(
            "INSERT INTO handoffs (run_id, item_kind, item_id, thread, business, cause, summary,"
            " draft_id, status, question) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                None if question is None else json.dumps(asdict(question)),
            ),
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def add_draft(
        self,
        *,
        run_id: int | None,
        domain: str,
        recipient: str,
        subject: str,
        text: str,
        facts_used: Sequence[str],
        checks: Sequence[CheckResult],
        status: DraftStatus,
        kind: DraftKind,
        answers: Sequence[Question],
        guidance: Sequence[Guidance],
    ) -> int:
        """Add a Draft of a kind, queued or failed, with every check's result, for a reply the
        questions it answers, and the Guidance it records, to the Thread of a Business already
        drafted for. ``run_id`` is None for a Draft written outside a run. thread_save.py is
        what adds Drafts and decides their kind: a Thread never has two waiting, and memory
        refuses a second."""
        cursor = self._db.execute(
            "INSERT INTO drafts (run_id, domain, kind, recipient, subject, text, facts_used,"
            " status, checks, answers) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                domain,
                kind,
                recipient,
                subject,
                text,
                json.dumps(list(facts_used)),
                status,
                json.dumps([asdict(check) for check in checks]),
                json.dumps([asdict(question) for question in answers]),
            ),
        )
        draft_id = cursor.lastrowid
        assert draft_id is not None
        self._db.executemany(
            "INSERT INTO guidance (draft_id, handoff_id, text) VALUES (?, ?, ?)",
            [(draft_id, given.handoff_id, given.text) for given in guidance],
        )
        return draft_id

    def written_outside_run(
        self,
        draft_id: int,
        written_at: datetime,
        facts_as_at: date,
        usage: Sequence[RoleUsage],
        facts: Sequence[Fact],
    ) -> None:
        """Record when a Draft written outside a run was written, the run date its Fact sheet was
        read as at, what its calls cost, and the Facts in force it was written from."""
        self._db.execute(
            "INSERT INTO drafts_outside_runs (draft_id, written_at, facts_as_at, usage)"
            " VALUES (?, ?, ?, ?)",
            (
                draft_id,
                written_at.isoformat(),
                facts_as_at.isoformat(),
                json.dumps([asdict(role) for role in usage]),
            ),
        )
        self._db.executemany(
            "INSERT INTO facts_outside_runs (draft_id, position, fact, detail) VALUES (?, ?, ?, ?)",
            [(draft_id, position, fact.name, fact.detail) for position, fact in enumerate(facts)],
        )

    def guidance_failed(self, draft_id: int, handoff_id: int, reason: str) -> None:
        """Record on a Hand-off why the Draft written from the Guidance just given on it failed
        its checks."""
        self._db.execute(
            "UPDATE guidance SET failure = ? WHERE draft_id = ? AND handoff_id = ?",
            (reason, draft_id, handoff_id),
        )

    def usage_outside_runs(self) -> list[RoleUsage]:
        """What every Draft written outside a run cost, totalled by role and model, in role
        order."""
        totals: dict[tuple[Role, str], RoleUsage] = {}
        for (usage,) in self._db.execute("SELECT usage FROM drafts_outside_runs ORDER BY rowid"):
            for role in map(_role_usage, json.loads(usage)):
                total = totals.get((role.role, role.model))
                if total is not None:
                    role = RoleUsage(
                        role=role.role,
                        model=role.model,
                        calls=total.calls + role.calls,
                        input_tokens=total.input_tokens + role.input_tokens,
                        output_tokens=total.output_tokens + role.output_tokens,
                        cost_usd=total.cost_usd + role.cost_usd,
                    )
                totals[role.role, role.model] = role
        return sorted(totals.values(), key=lambda usage: list(Role).index(usage.role))

    def latest_run_date(self) -> date | None:
        """The date of the latest run, whatever its status: the date the Facts in force are read
        as at between runs (see ``read_fact_sheet_in_force``). None before the first run."""
        (latest,) = self._db.execute("SELECT MAX(run_date) FROM runs").fetchone()
        return None if latest is None else date.fromisoformat(latest)

    def prospect(self, prospect_id: str, run_id: int | None) -> Prospect | None:
        """A Prospect, as the list of the run's date gave it, or, without a run, as the latest
        list holding it did. None when no list did."""
        row = self._db.execute(
            "SELECT fields FROM prospects WHERE prospect_id = ?"
            " ORDER BY run_date = (SELECT run_date FROM runs WHERE id = ?) DESC, rowid DESC"
            " LIMIT 1",
            (prospect_id, run_id),
        ).fetchone()
        return None if row is None else Prospect(json.loads(row[0]))

    def withdraw_draft(self, draft_id: int, reason: str) -> bool:
        """Mark a queued Draft withdrawn, with the one line saying why. It can never be approved.
        A Draft that is not queued is left as it is. Returns whether it was withdrawn."""
        cursor = self._db.execute(
            "UPDATE drafts SET status = ?, withdrawn_reason = ? WHERE id = ? AND status = ?",
            (DraftStatus.WITHDRAWN, reason, draft_id, DraftStatus.QUEUED),
        )
        return cursor.rowcount == 1

    def draft(self, draft_id: int) -> Draft | None:
        """A Draft, whatever its status. None when there is no such Draft."""
        found = self._drafts("WHERE d.id = ?", (draft_id,))
        return found[0] if found else None

    def facts_no_longer_in_force(
        self, draft_id: int, in_force: Mapping[str, str]
    ) -> FactsNoLongerInForce:
        """The Facts a Draft used that are no longer in force with the detail it was written
        from, given the Facts in force now (``in_force``, Fact name -> detail): each that
        ``in_force`` gives another detail, and each it no longer has. Empty for no such Draft.

        A Draft a run wrote was written from the Facts in force kept with that run; one written
        outside a run, from those kept with it, or, for one written before they were kept, from
        those kept with the latest run on or before the run date its Fact sheet was read as at.
        A Fact it used that the Facts it was written from lack is left out (a name that was never
        on the Fact sheet): nothing says what it said."""
        row = self._db.execute(
            "SELECT d.run_id, d.facts_used, o.facts_as_at FROM drafts d"
            " LEFT JOIN drafts_outside_runs o ON o.draft_id = d.id WHERE d.id = ?",
            (draft_id,),
        ).fetchone()
        if row is None:
            return FactsNoLongerInForce()
        run_id, facts_used, facts_as_at = row
        if run_id is not None:
            rows = self._db.execute(
                "SELECT fact, detail FROM facts_in_force WHERE run_id = ?", (run_id,)
            )
        else:
            rows = self._db.execute(
                "SELECT fact, detail FROM facts_outside_runs WHERE draft_id = ?1"
                " UNION ALL SELECT fact, detail FROM facts_in_force WHERE NOT EXISTS"
                "  (SELECT 1 FROM facts_outside_runs WHERE draft_id = ?1) AND run_id ="
                "  (SELECT r.id FROM runs r WHERE r.run_date <= ?2"
                "  AND EXISTS (SELECT 1 FROM facts_in_force f WHERE f.run_id = r.id)"
                "  ORDER BY r.run_date DESC, r.id DESC LIMIT 1)",
                (draft_id, facts_as_at),
            )
        written: dict[str, str] = dict(rows.fetchall())
        used = [name for name in dict.fromkeys(json.loads(facts_used)) if name in written]
        return FactsNoLongerInForce(
            changed=tuple(
                name for name in used if name in in_force and in_force[name] != written[name]
            ),
            removed=tuple(name for name in used if name not in in_force),
        )

    def first_prospect(self, business: Business) -> Prospect:
        """The Prospect a Business was first drafted for: the one its Thread is named by."""
        (fields,) = self._db.execute(
            "SELECT fields FROM prospects WHERE prospect_id = ? AND domain = ?"
            " ORDER BY rowid LIMIT 1",
            (business.thread, business.domain),
        ).fetchone()
        return Prospect(json.loads(fields))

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
        domain, thread, business, kind, recipient, subject, text = self._db.execute(
            "SELECT b.domain, b.thread, b.name, d.kind, d.recipient, d.subject,"
            " COALESCE(e.text, d.text) FROM drafts d JOIN businesses b USING (domain)"
            " LEFT JOIN draft_edits e ON e.draft_id = d.id WHERE d.id = ?",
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
            kind=DraftKind(kind),
            recipient=recipient,
            subject=subject,
            text=text,
            approved_at=approved_at,
        )

    def edit_draft(
        self, draft_id: int, text: str, checks: Sequence[CheckResult], edited_at: datetime
    ) -> None:
        """Keep a person's edit of a Draft's text, replacing any earlier edit. The Writer's text
        is kept as it was. The caller checks that it may be, inside a transaction."""
        self._db.execute(
            "INSERT INTO draft_edits (draft_id, text, checks, edited_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (draft_id) DO UPDATE"
            " SET text = excluded.text, checks = excluded.checks, edited_at = excluded.edited_at",
            (
                draft_id,
                text,
                json.dumps([asdict(check) for check in checks]),
                edited_at.isoformat(),
            ),
        )

    def reject(self, draft_id: int) -> None:
        """Mark a Draft rejected. Its Business keeps its record, so it is never redrafted."""
        self._db.execute(
            "UPDATE drafts SET status = ? WHERE id = ?", (DraftStatus.REJECTED, draft_id)
        )

    def add_contact(self, domain: str, name: str, summary: str, contacted_at: datetime) -> Business:
        """Record a contact with a Business made outside the pipeline: the Business is added as
        Contacted, its Thread named by its domain. The caller checks that it may be, inside a
        transaction."""
        business = Business(domain, name, domain, BusinessState.CONTACTED)
        self._db.execute(
            "INSERT INTO businesses (domain, name, thread, state) VALUES (?, ?, ?, ?)",
            (business.domain, business.name, business.thread, business.state),
        )
        self._db.execute(
            "INSERT INTO contacts (domain, summary, contacted_at) VALUES (?, ?, ?)",
            (domain, summary, contacted_at.isoformat()),
        )
        return business

    def add_reply(self, domain: str, reply: Reply) -> None:
        """Append a reply to its Business's Thread, with its identifier."""
        self._db.execute(
            "INSERT INTO messages (domain, kind, at, subject, text, reply_id)"
            " VALUES (?, ?, ?, NULL, ?, ?)",
            (domain, MessageKind.REPLY, reply.received_at.isoformat(), reply.message, reply.id),
        )

    def latest_message(self, domain: str) -> Message | None:
        """The latest message in a Business's Thread; None when it has none."""
        row = self._db.execute(
            f"{_SELECT_MESSAGES} WHERE m.domain = ? ORDER BY m.id DESC LIMIT 1", (domain,)
        ).fetchone()
        return None if row is None else _message(*row[1:])

    def suppress(self, domain: str, suppressed_on: date, reply: str, rule: str) -> None:
        """Suppress a Business for good because of a Stop, recording the reply that asked."""
        self._db.execute(
            "UPDATE businesses SET state = ? WHERE domain = ?", (BusinessState.SUPPRESSED, domain)
        )
        self._db.execute(
            "INSERT INTO suppressions (domain, suppressed_on, reply, rule) VALUES (?, ?, ?, ?)",
            (domain, suppressed_on.isoformat(), reply, rule),
        )

    def suppressions(self, domain: str | None = None) -> list[Suppression]:
        """Every Suppression, in the order made, each with the reason of the decision on the
        reply that asked; with ``domain``, only that Business's."""
        rows = self._db.execute(
            "SELECT s.domain, b.name, b.thread, s.suppressed_on, s.reply, s.rule,"
            " (SELECT dec.reason FROM decisions dec JOIN runs r ON r.id = dec.run_id"
            "  WHERE r.run_date = s.suppressed_on AND dec.item_kind = ? AND dec.item_id = s.reply"
            "  AND dec.outcome = ? ORDER BY dec.id DESC LIMIT 1)"
            " FROM suppressions s JOIN businesses b USING (domain)"
            " WHERE ?3 IS NULL OR s.domain = ?3 ORDER BY s.rowid",
            (ItemKind.REPLY, Outcome.STOP, domain),
        )
        return [
            Suppression(
                domain=domain,
                business=name,
                thread=thread,
                suppressed_on=date.fromisoformat(suppressed_on),
                reply=reply,
                rule=rule,
                reason=reason or "",
            )
            for domain, name, thread, suppressed_on, reply, rule, reason in rows
        ]

    def thread(self, thread: str, unsubscribe_line: str = "") -> Thread | None:
        """A Thread, by its name, with its messages, Drafts and Prospects, each in order, and
        each Draft's body without ``unsubscribe_line``. None when there is no such Thread."""
        handoffs = tuple(self._handoffs("WHERE h.thread = ? ORDER BY h.id", (thread,)))
        row = self._db.execute(
            "SELECT domain, name, thread, state FROM businesses WHERE thread = ?", (thread,)
        ).fetchone()
        if row is None:
            if not handoffs:
                return None
            business = self._new_business(handoffs[0])
            return Thread(
                business=business,
                messages=(),
                drafts=(),
                prospects=self._thread_prospects(business.domain) if business.domain else (),
                handoffs=handoffs,
                unsubscribe_line=unsubscribe_line,
            )
        domain, name, thread, state = row
        messages = self._db.execute(
            f"{_SELECT_MESSAGES} WHERE m.domain = ? ORDER BY m.id", (domain,)
        ).fetchall()
        origins = self._draft_origins(domain)
        return Thread(
            business=Business(domain, name, thread, BusinessState(state)),
            messages=tuple(_message(*message) for (_, *message) in messages),
            drafts=tuple(
                ThreadDraft(
                    draft,
                    *origins[draft.id],
                    without_unsubscribe_line(draft.text, unsubscribe_line),
                )
                for draft in self._drafts("WHERE d.domain = ? ORDER BY d.id", (domain,))
            ),
            prospects=self._thread_prospects(domain),
            handoffs=handoffs,
            stop=next(iter(self.suppressions(domain)), None),
            unsubscribe_line=unsubscribe_line,
        )

    def _new_business(self, handoff: HandOff) -> Business:
        """The Business of a Hand-off whose Thread no Business has, since none was drafted for:
        new, and known by its Prospect's email domain. A reply naming a Thread that does not
        exist gives no domain."""
        prospect = None
        if handoff.item_kind is ItemKind.PROSPECT:
            prospect = self.prospect(handoff.item_id, handoff.run_id)
        domain = prospect.domain if prospect is not None and prospect.domain else ""
        return Business(domain, handoff.business, handoff.thread, BusinessState.NEW)

    def threads(self) -> list[ThreadSummary]:
        """One row per Business with at least one message, a queued Draft or an open Hand-off,
        in the order the Businesses were first drafted for, each with its open Hand-offs and the
        replies an approved email answered; then one per Thread with an open Hand-off that no
        Business has yet, in the order opened."""
        waiting = {draft.thread: draft for draft in self.queue()}
        handoffs: defaultdict[str, list[HandOff]] = defaultdict(list)
        for handoff in self.handoffs(HandOffStatus.OPEN):
            handoffs[handoff.thread].append(handoff)
        counts: Counter[str] = Counter()
        latest: dict[str, Message] = {}
        for domain, *message in self._db.execute(f"{_SELECT_MESSAGES} ORDER BY m.id"):
            counts[domain] += 1
            latest[domain] = _message(*message)
        answered: defaultdict[str, list[str]] = defaultdict(list)
        approved = (DraftStatus.APPROVED, DraftStatus.APPROVED)
        for domain, reply in self._db.execute(_SELECT_ANSWERED_REPLIES, approved):
            answered[domain].append(reply)
        rows = self._db.execute(
            "SELECT domain, name, thread, state FROM businesses ORDER BY rowid"
        ).fetchall()
        recorded = {thread for _, _, thread, _ in rows}
        return [
            *(
                ThreadSummary(
                    business=Business(domain, name, thread, BusinessState(state)),
                    waiting_draft=waiting.get(thread),
                    message_count=counts[domain],
                    last_message=latest.get(domain),
                    handoffs=tuple(handoffs[thread]),
                    answered_replies=tuple(answered[domain]),
                )
                for domain, name, thread, state in rows
                if counts[domain] or thread in waiting or handoffs[thread]
            ),
            *(
                ThreadSummary(
                    business=self._new_business(on_thread[0]),
                    waiting_draft=None,
                    message_count=0,
                    last_message=None,
                    handoffs=tuple(on_thread),
                )
                for thread, on_thread in handoffs.items()
                if thread not in recorded
            ),
        ]

    def _draft_origins(self, domain: str) -> dict[int, tuple[date | None, str | None]]:
        """Draft id -> the date of the run that wrote it, and the one-line reason of the
        decision that drafted it in that run: for a first email, the decision on a Prospect of
        the Business; for a reply or a Follow-up, the decision on the latest reply it answers."""
        rows = self._db.execute(
            "SELECT d.id, r.run_date, CASE WHEN d.kind = ? THEN"
            " (SELECT dec.reason FROM decisions dec"
            "  JOIN prospects p ON p.run_date = r.run_date AND p.prospect_id = dec.item_id"
            "  WHERE dec.run_id = d.run_id AND dec.item_kind = ? AND dec.outcome = ?"
            "  AND p.domain = d.domain ORDER BY dec.id LIMIT 1)"
            " ELSE (SELECT dec.reason FROM decisions dec, json_each(d.answers) answer"
            "  WHERE dec.run_id = d.run_id AND dec.item_kind = ?"
            "  AND dec.item_id = json_extract(answer.value, '$.reply') AND dec.outcome IN (?, ?)"
            "  ORDER BY dec.id DESC LIMIT 1) END"
            " FROM drafts d LEFT JOIN runs r ON r.id = d.run_id WHERE d.domain = ?",
            (
                DraftKind.FIRST_EMAIL,
                ItemKind.PROSPECT,
                Outcome.DRAFT,
                ItemKind.REPLY,
                Outcome.DRAFT,
                Outcome.DRAFT_AND_HAND_OFF,
                domain,
            ),
        )
        return {
            draft_id: (None if run_date is None else date.fromisoformat(run_date), reason)
            for draft_id, run_date, reason in rows
        }

    def _thread_prospects(self, domain: str) -> tuple[ThreadProspect, ...]:
        """Every Prospect of a Business in the order read, each with the last decision on it:
        those at its domain, and at one that is the same Business, such as a subdomain."""
        rows = self._db.execute(
            "SELECT p.run_date, p.fields, dec.item_kind, dec.item_id, dec.subject, dec.outcome,"
            " dec.rule, dec.reason, dec.failures FROM prospects p"
            " JOIN runs r ON r.run_date = p.run_date"
            " JOIN decisions dec ON dec.run_id = r.id AND dec.item_kind = ?"
            " AND dec.item_id = p.prospect_id"
            " WHERE same_business(p.domain, ?) ORDER BY p.rowid, dec.id",
            (ItemKind.PROSPECT, domain),
        )
        found: dict[tuple[str, str], ThreadProspect] = {}
        for run_date, fields, kind, item_id, subject, outcome, rule, reason, failures in rows:
            found[run_date, item_id] = ThreadProspect(
                fields=shown_fields(Prospect(json.loads(fields))),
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

    def outbox(self, using_fact: str | None = None) -> list[OutboxEntry]:
        """Every Outbox entry, in the order approved; with ``using_fact``, only those whose
        Draft used that Fact."""
        rows = self._db.execute(
            "SELECT o.draft_id, b.thread, b.name, d.kind, o.recipient, o.subject, o.text,"
            " o.approved_at FROM outbox o JOIN drafts d ON d.id = o.draft_id"
            " JOIN businesses b USING (domain)"
            " WHERE ?1 IS NULL OR ?1 IN (SELECT value FROM json_each(d.facts_used))"
            " ORDER BY o.id",
            (using_fact,),
        )
        return [
            OutboxEntry(
                draft_id=draft_id,
                thread=thread,
                business=name,
                kind=DraftKind(kind),
                recipient=recipient,
                subject=subject,
                text=text,
                approved_at=datetime.fromisoformat(approved_at),
            )
            for draft_id, thread, name, kind, recipient, subject, text, approved_at in rows
        ]

    def businesses(self) -> dict[str, Business]:
        """Every Business drafted for, by domain."""
        rows = self._db.execute("SELECT domain, name, thread, state FROM businesses")
        return {
            domain: Business(domain, name, thread, BusinessState(state))
            for domain, name, thread, state in rows
        }

    def named_threads(self) -> dict[str, Business]:
        """Every Thread memory names, by its id, with its Business: each Business drafted for or
        contacted, and each new one known only from a Hand-off on a Thread no Business has, open
        or resolved, as the Threads list shows one. A new Business has no domain when no
        Hand-off on its Thread gives one, as for a reply naming a Thread that does not exist."""
        named = {business.thread: business for business in self.businesses().values()}
        for handoff in self._handoffs(
            "WHERE h.thread NOT IN (SELECT thread FROM businesses) ORDER BY h.id", ()
        ):
            known = named.get(handoff.thread)
            if known is None or not known.domain:
                business = self._new_business(handoff)
                if known is None or business.domain:
                    named[handoff.thread] = business
        return named

    def queue(self) -> list[Draft]:
        """The queued Drafts, oldest first."""
        return self._drafts("WHERE d.status = ? ORDER BY d.id", (DraftStatus.QUEUED,))

    def waiting_draft(self, domain: str) -> Draft | None:
        """The Draft waiting on a Business's Thread; None when none is."""
        found = self._drafts(
            "WHERE d.status = ? AND d.domain = ? ORDER BY d.id", (DraftStatus.QUEUED, domain)
        )
        return found[0] if found else None

    def _drafts(self, where: str, parameters: Sequence[object]) -> list[Draft]:
        """The Drafts a ``where`` clause (fixed text in this module) picks."""
        rows = self._db.execute(f"{_SELECT_DRAFTS} {where}", parameters).fetchall()
        guidance: defaultdict[int, list[Guidance]] = defaultdict(list)
        for draft_id, handoff_id, text in self._db.execute(
            "SELECT draft_id, handoff_id, text FROM guidance"
            " WHERE draft_id IN (SELECT value FROM json_each(?)) ORDER BY rowid",
            (json.dumps([row[0] for row in rows]),),
        ):
            guidance[draft_id].append(Guidance(handoff_id=handoff_id, text=text))
        return [
            Draft(
                id=id_,
                thread=thread,
                business=name,
                kind=DraftKind(kind),
                recipient=recipient,
                subject=subject,
                text=text if edited_text is None else edited_text,
                facts_used=tuple(json.loads(facts_used)),
                status=DraftStatus(status),
                checks=tuple(
                    CheckResult(**check)
                    for check in json.loads(checks if edited_checks is None else edited_checks)
                ),
                withdrawn_reason=withdrawn_reason,
                writer_text=None if edited_text is None else text,
                edited_at=None if edited_at is None else datetime.fromisoformat(edited_at),
                answers=tuple(_question(answer) for answer in json.loads(answers)),
                guidance=tuple(guidance[id_]),
                written_at=None if written_at is None else datetime.fromisoformat(written_at),
                usage=() if usage is None else tuple(map(_role_usage, json.loads(usage))),
            )
            for (
                id_,
                thread,
                name,
                kind,
                recipient,
                subject,
                text,
                facts_used,
                status,
                checks,
                withdrawn_reason,
                edited_text,
                edited_checks,
                edited_at,
                answers,
                written_at,
                usage,
            ) in rows
        ]

    def handoffs(self, status: HandOffStatus) -> list[HandOff]:
        """The Hand-offs in a status, oldest first, each with any failed Draft it carries."""
        return self._handoffs("WHERE h.status = ? ORDER BY h.id", (status,))

    def handoff(self, handoff_id: int) -> HandOff | None:
        found = self._handoffs("WHERE h.id = ?", (handoff_id,))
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
        question: str | None,
        guidance: str | None,
        guidance_draft_id: int | None,
        guidance_failure: str | None,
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
            question=None if question is None else _question(json.loads(question)),
            guidance=guidance,
            guidance_draft=None if guidance_draft_id is None else self._draft(guidance_draft_id),
            guidance_failure=guidance_failure,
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
            "SELECT d.item_kind, d.item_id, d.subject, d.outcome, d.rule, d.reason, d.failures,"
            " r.role FROM decisions d LEFT JOIN deferred_roles r"
            " ON r.run_id = d.run_id AND r.item_kind = d.item_kind AND r.item_id = d.item_id"
            " WHERE d.run_id = ? ORDER BY d.id",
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
                role=None if role is None else Role(role),
            )
            for item_kind, item_id, subject, outcome, rule, reason, failures, role in rows
        ]

    def run_decisions(self, run_id: int) -> list[RunDecision] | None:
        """A run's decisions in the order made, each with the Thread its item's Business has
        now, the Prospect it was about and when a reply was received. None when there is no
        such run."""
        found = self._db.execute("SELECT run_date FROM runs WHERE id = ?", (run_id,)).fetchone()
        if found is None:
            return None
        prospects = {
            prospect.id: prospect for prospect in self.prospects(date.fromisoformat(found[0]))
        }
        threads = {business.domain: business.thread for business in self.businesses().values()}
        on_handoffs = {
            (ItemKind(kind), item_id): thread
            for kind, item_id, thread in self._db.execute(
                "SELECT item_kind, item_id, thread FROM handoffs ORDER BY id"
            )
        }
        # Longest first, so that a reply is matched to the Thread its identifier names in full.
        names = sorted({*threads.values(), *on_handoffs.values()}, key=len, reverse=True)
        drafts = dict(
            self._db.execute("SELECT d.id, b.thread FROM drafts d JOIN businesses b USING (domain)")
        )
        rows = []
        for decision in self.decisions(run_id):
            key = (decision.item_kind, decision.item_id)
            match decision.item_kind:
                case ItemKind.PROSPECT:
                    prospect = prospects.get(decision.item_id)
                    domain = None if prospect is None else prospect.domain
                    thread = _thread_at(domain, threads) or on_handoffs.get(key)
                    shown = () if prospect is None else shown_fields(prospect)
                    rows.append(RunDecision(decision, thread, fields=shown))
                case ItemKind.REPLY:
                    # A reply's identifier starts with the Thread as its file named it, which
                    # may differ from the Thread's own id in case.
                    thread = next(
                        (
                            name
                            for name in names
                            if decision.item_id[len(name) : len(name) + 1] == " "
                            and thread_key(decision.item_id[: len(name)]) == thread_key(name)
                        ),
                        None,
                    )
                    received = None if thread is None else decision.item_id[len(thread) + 1 :]
                    rows.append(RunDecision(decision, thread, received_at=_received_at(received)))
                case ItemKind.DRAFT:
                    rows.append(RunDecision(decision, drafts.get(int(decision.item_id))))
                case ItemKind.THREAD:
                    rows.append(RunDecision(decision, decision.item_id))
                case ItemKind.FACT_CHANGE:
                    rows.append(RunDecision(decision, None))
        return rows
