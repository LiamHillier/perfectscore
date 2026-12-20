"""Memory: every database read and write. One SQLite file per Client, inside its folder.

The schema is created on open. There is no migrations tool: a table a later version
adds is created with ``IF NOT EXISTS``.
"""

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path

from outreach.domain import (
    Alert,
    Business,
    BusinessState,
    Decision,
    Draft,
    DraftStatus,
    ItemKind,
    Outcome,
    Prospect,
    RoleUsage,
    RuleFailure,
    Run,
    RunStatus,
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

-- Every item a run has finished with, keyed by its run date and identifier. A deferred item is
-- not here, so the next run of its date takes it up again.
CREATE TABLE IF NOT EXISTS processed (
    run_date TEXT NOT NULL,
    item_kind TEXT NOT NULL,
    item_id TEXT NOT NULL,
    run_id INTEGER NOT NULL REFERENCES runs (id),
    PRIMARY KEY (run_date, item_kind, item_id)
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
    status TEXT NOT NULL        -- a DraftStatus
);
"""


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

    def mark_processed(self, run_id: int, run_date: date, decisions: Sequence[Decision]) -> None:
        """Mark each decided item processed, so no later run of its date takes it up again."""
        self._db.executemany(
            "INSERT INTO processed (run_date, item_kind, item_id, run_id) VALUES (?, ?, ?, ?)",
            [
                (run_date.isoformat(), decision.item_kind, decision.item_id, run_id)
                for decision in decisions
            ],
        )

    def processed(self, run_date: date, item_kind: ItemKind) -> set[str]:
        """The identifiers of the items of a kind that a run of the date has finished with."""
        rows = self._db.execute(
            "SELECT item_id FROM processed WHERE run_date = ? AND item_kind = ?",
            (run_date.isoformat(), item_kind),
        )
        return {item_id for (item_id,) in rows}

    def add_first_email(
        self,
        run_id: int,
        prospect: Prospect,
        subject: str,
        text: str,
        facts_used: Sequence[str],
    ) -> int:
        """Queue a first email to a Prospect's Business, which makes the Business Claimed."""
        self._db.execute(
            "INSERT INTO businesses (domain, name, thread, state) VALUES (?, ?, ?, ?)",
            (prospect.domain, prospect.business_name, prospect.id, BusinessState.CLAIMED),
        )
        cursor = self._db.execute(
            "INSERT INTO drafts (run_id, domain, recipient, subject, text, facts_used, status)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                prospect.domain,
                prospect.email,
                subject,
                text,
                json.dumps(list(facts_used)),
                DraftStatus.QUEUED,
            ),
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def businesses(self) -> dict[str, Business]:
        """Every Business drafted for, by domain."""
        rows = self._db.execute("SELECT domain, name, thread, state FROM businesses")
        return {
            domain: Business(domain, name, thread, BusinessState(state))
            for domain, name, thread, state in rows
        }

    def queue(self) -> list[Draft]:
        """The queued Drafts, oldest first."""
        rows = self._db.execute(
            "SELECT d.id, b.thread, b.name, d.recipient, d.subject, d.text, d.facts_used,"
            " d.status FROM drafts d JOIN businesses b USING (domain)"
            " WHERE d.status = ? ORDER BY d.id",
            (DraftStatus.QUEUED,),
        )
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
            )
            for id_, thread, name, recipient, subject, text, facts_used, status in rows
        ]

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
