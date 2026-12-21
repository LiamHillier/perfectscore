"""Client loading: reads a Client folder into a validated object. All file reading is here.

It also says how each of a Client's data files is written (its name and header row), and writes
the files runs leave in a Client folder: a stopped run's alert, each run's report, and the Outbox
file, which only approval appends to.
"""

import csv
import io
import json
import re
import shutil
import tomllib
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from outreach.checks import DraftStandard
from outreach.domain import (
    Alert,
    Fact,
    FactChange,
    FactSheet,
    OutboxEntry,
    Prospect,
    RefusedError,
    Reply,
)
from outreach.paths import shown_path
from outreach.rules import FieldRule, Operator, build_check

# The files of a Client folder.
IDENTITY_FILE = "identity.toml"
RULES_FILE = "rules.toml"
DO_NOT_CONTACT_FILE = "do-not-contact.csv"
FACT_SHEET_FILE = "fact-sheet.csv"
SKILL_FILE = "SKILL.md"
INBOX_DIR = "inbox"  # one folder per run date, named YYYY-MM-DD
PROSPECTS_FILE = "prospects.csv"
REPLIES_FILE = "replies.csv"
FACT_CHANGES_FILE = "fact-changes.csv"  # in an inbox folder: Facts changed from that date on
#: What a person writes in a Client folder: everything a run reads, and nothing a run writes.
OWN_FILES = (IDENTITY_FILE, RULES_FILE, SKILL_FILE, FACT_SHEET_FILE, DO_NOT_CONTACT_FILE, INBOX_DIR)
ALERTS_DIR = "alerts"  # written by a stopped run, one file each
REPORTS_DIR = "reports"  # one file per run: what it decided, and the queue it left
OUTBOX_FILE = "outbox.jsonl"  # appended to by approval, and by nothing else
#: What runs and approvals write into a Client folder; the Client's own files are the rest.
WRITTEN_BY_RUNS = (OUTBOX_FILE, ALERTS_DIR, REPORTS_DIR)

# The columns of each data file whose columns are the same for every Client. A Prospect list's
# are the Client's own, mapped by its rules file.
FACT_SHEET_COLUMNS = ("fact", "detail")
FACT_CHANGES_COLUMNS = ("fact", "new detail")
#: The second, the date each was added, is optional.
DO_NOT_CONTACT_COLUMNS = ("email_domain", "added")
REPLY_COLUMNS = ("thread", "received_at", "message")


class InboxFile(StrEnum):
    """One of an inbox date's files, named as Setup names it."""

    #: The day's Prospects, in the columns the Client's rules map.
    BUSINESS_LIST = "business list"
    #: Facts changed from that date on.
    FACT_CHANGES = "fact changes"
    REPLIES = "replies"


class UndatedFile(StrEnum):
    """One of a Client's data files that belongs to no inbox date."""

    FACT_SHEET = "fact sheet"
    DO_NOT_CONTACT_LIST = "do-not-contact list"


@dataclass(frozen=True)
class DataFileFormat:
    """How one kind of a Client's data file is written."""

    kind: InboxFile | UndatedFile
    #: The file's name: in the Client's folder, or in an inbox date's folder for an inbox file.
    name: str
    #: The header row every Client's file of the kind has; None for a business list, whose
    #: columns are the Client's own.
    header: str | None


#: Every kind of data file a Client has, in the order Setup shows them.
DATA_FILES = (
    DataFileFormat(UndatedFile.FACT_SHEET, FACT_SHEET_FILE, ",".join(FACT_SHEET_COLUMNS)),
    DataFileFormat(
        UndatedFile.DO_NOT_CONTACT_LIST, DO_NOT_CONTACT_FILE, ",".join(DO_NOT_CONTACT_COLUMNS)
    ),
    DataFileFormat(InboxFile.BUSINESS_LIST, PROSPECTS_FILE, None),
    DataFileFormat(InboxFile.FACT_CHANGES, FACT_CHANGES_FILE, ",".join(FACT_CHANGES_COLUMNS)),
    DataFileFormat(InboxFile.REPLIES, REPLIES_FILE, ",".join(REPLY_COLUMNS)),
)


def data_file_format(kind: InboxFile | UndatedFile) -> DataFileFormat:
    """How a data file of the kind is written."""
    return next(written for written in DATA_FILES if written.kind == kind)


def inbox_file_path(run_date: date, file: InboxFile) -> str:
    """Where an inbox date's file is, within the Client's folder, such as
    ``inbox/2026-12-21/prospects.csv``."""
    return f"{INBOX_DIR}/{run_date.isoformat()}/{data_file_format(file).name}"


#: Where the Fact sheet file waits, beside itself, while a run goes without it.
MOVED_ASIDE = f"{FACT_SHEET_FILE}.moved-aside"

#: Fields the column mapping must name: the pipeline itself needs them.
REQUIRED_FIELDS = ("id", "business", "email")

type _Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ClientFolderError(Exception):
    """A file in a Client folder is missing or invalid: ``path`` is the file, ``cause`` why."""

    def __init__(self, path: Path, cause: str) -> None:
        super().__init__(f"{path}: {cause}")
        self.path = path
        self.cause = cause


class Identity(BaseModel):
    """How the Client appears in every email, from its identity file, every line checked as a
    run reads it. The lines as a person edits them, before they are checked, are
    ``SetupIdentity``."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    #: The Client's name as it must appear.
    name: _Text
    sender_name: _Text
    sign_off: _Text
    #: Appended by code to every Draft, word for word.
    unsubscribe_line: _Text
    first_email_subject: _Text
    #: A short line the dashboard shows under the Client's name.
    tagline: _Text | None = None


@dataclass(frozen=True)
class Rules:
    """The Client's rules file, validated."""

    #: Field name -> the column of the Prospect list that holds it.
    columns: Mapping[str, str]
    #: In file order, which is the order they run in.
    field_rules: tuple[FieldRule, ...]
    #: Plain sentences the Decider applies, in file order.
    judgement_rules: tuple[str, ...]
    #: Names of Facts the Writer is never shown when it writes a first email, in file order.
    first_email_leaves_out: tuple[str, ...]
    #: Phrases no Draft may use, because they promise what the Client cannot.
    promise_wording: tuple[str, ...]
    #: Words and phrases that make a reply a Stop, caught in code before any model is asked.
    stop_keywords: tuple[str, ...] = ()
    #: What a reply may ask about that always goes to a person, never answered from the Fact
    #: sheet, as the rules file names them.
    handoff_topics: tuple[str, ...] = ()


@dataclass(frozen=True)
class Skill:
    """The Client's Skill: a Claude Skill file holding its business rules and tone."""

    name: Annotated[str, Field(description="Lower-case letters, digits and hyphens.")]
    description: Annotated[
        str, Field(description="What it is for and when to use it, in one line.")
    ]
    #: Everything after the frontmatter: what the Writer writes under.
    body: Annotated[
        str, Field(description="Markdown: the business rules and the tone of the emails.")
    ]


@dataclass(frozen=True)
class Client:
    folder: Path
    identity: Identity
    rules: Rules
    skill: Skill
    #: Lower-cased email domains of the Businesses never to contact.
    do_not_contact: frozenset[str]

    @property
    def draft_standard(self) -> DraftStandard:
        """What code holds every Draft of the Client to."""
        return DraftStandard(
            client_name=self.identity.name,
            unsubscribe_line=self.identity.unsubscribe_line,
            promise_wording=self.rules.promise_wording,
        )


@dataclass(frozen=True)
class Inbox:
    """What arrived for one run date."""

    prospects: tuple[Prospect, ...]
    replies: tuple[Reply, ...] = ()


def require_client_folder(folder: Path) -> Path:
    """The folder, if it is there. Raises ClientFolderError naming it if not."""
    if not folder.is_dir():
        raise ClientFolderError(folder, "there is no Client folder here")
    return folder


def load_client(folder: Path) -> Client:
    """Read and validate a Client folder. Raises ClientFolderError naming the problem."""
    require_client_folder(folder)
    return Client(
        folder=folder,
        identity=read_identity(folder),
        rules=read_rules(folder),
        skill=read_skill(folder),
        do_not_contact=read_do_not_contact(folder),
    )


def read_identity(folder: Path) -> Identity:
    """The Client's identity file, validated. Raises ClientFolderError naming the problem."""
    path = folder / IDENTITY_FILE
    return _validate(Identity, _read_toml(path), path)


def read_skill(folder: Path) -> Skill:
    """The Client's Skill file, validated. Raises ClientFolderError naming the problem."""
    return _read_skill(folder / SKILL_FILE)


def read_rules(folder: Path) -> Rules:
    """The Client's rules file, validated. Raises ClientFolderError naming the problem."""
    return _load_rules(folder / RULES_FILE)


# The same readers on text not yet written, so a file can be checked exactly as a run would read
# it before it replaces the one at ``path``. Each raises ClientFolderError naming ``path``.


def parse_identity(text: str, path: Path) -> Identity:
    """An identity file's text, read as :func:`read_identity` reads the file at ``path``."""
    return _validate(Identity, _parse_toml(text, path), path)


def parse_rules(text: str, path: Path) -> Rules:
    """A rules file's text, read as :func:`read_rules` reads the file at ``path``."""
    return _rules_from(_parse_toml(text, path), path)


def parse_skill(text: str, path: Path) -> Skill:
    """A Skill file's text, read as :func:`read_skill` reads the file at ``path``."""
    return _parse_skill(text, path)


def replace_file(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` whole and exactly as given, or leave the file as it was: it is
    written beside the file first and then renamed over it, so nothing ever reads it
    half-written."""
    written = path.with_name(f"{path.name}.saving")
    try:
        written.write_text(text, encoding="utf-8", newline="")
        written.replace(path)
    finally:
        written.unlink(missing_ok=True)


@dataclass(frozen=True)
class DoNotContactEntry:
    """One Business on the do-not-contact list, by its lower-cased email domain."""

    domain: str
    #: When it was added, from the list's optional ``added`` column (YYYY-MM-DD). None when the
    #: list gives no date, or one that is not a date.
    added: date | None


def read_do_not_contact(folder: Path) -> frozenset[str]:
    """The lower-cased email domains on the Client's do-not-contact list, read fresh."""
    return frozenset(entry.domain for entry in read_do_not_contact_list(folder))


def read_do_not_contact_list(folder: Path) -> tuple[DoNotContactEntry, ...]:
    """The Client's do-not-contact list, read fresh, in file order. Raises ClientFolderError
    naming the problem when it is missing or has no ``email_domain`` column."""
    path = folder / DO_NOT_CONTACT_FILE
    if not path.exists():
        raise ClientFolderError(path, "file is missing")
    domain_column, added_column = DO_NOT_CONTACT_COLUMNS
    rows = _read_csv(path, [domain_column], optional=[added_column])
    return tuple(
        DoNotContactEntry(domain=domain, added=_date_or_none(row[added_column]))
        for row in rows
        if (domain := row[domain_column].lower())
    )


@dataclass(frozen=True)
class DataFile:
    """One of the Client's data files as it stands."""

    #: Word for word.
    text: str
    #: How many rows it has under its header; None when it does not read as CSV.
    rows: int | None


def read_data_file(path: Path) -> DataFile | None:
    """A data file of the Client's, word for word, with how many rows it has under its header;
    None when there is no such file. A file that is not UTF-8 is read with each bad byte
    replaced, so it can still be seen and replaced."""
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    try:
        records = [record for record in csv.reader(io.StringIO(text), strict=True) if record]
    except csv.Error:
        return DataFile(text=text, rows=None)
    return DataFile(text=text, rows=max(len(records) - 1, 0))


def read_file_text(path: Path) -> str | None:
    """A Client file's text as it stands, so a file a run would stop on can be seen and fixed;
    None when it is missing or cannot be read. Each byte that is not UTF-8 is replaced."""
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None


def _date_or_none(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def read_fact_sheet(folder: Path) -> dict[str, str]:
    """The Client's Fact sheet, read fresh from its file: Fact name -> detail, in file order.

    Raises ClientFolderError when it is missing, empty or does not parse, naming the cause.
    Nothing else stands in for it: there is no fallback to Facts remembered from a run.
    """
    path = folder / FACT_SHEET_FILE
    if not path.is_file():
        raise ClientFolderError(path, "file is missing")
    text = _read_text(path)
    if not text.strip():
        raise ClientFolderError(path, "file is empty")
    facts = _parse_facts(text, path, FACT_SHEET_COLUMNS)
    if not facts:
        raise ClientFolderError(path, "file has no Facts")
    return facts


def read_fact_sheet_in_force(folder: Path, run_date: date) -> FactSheet:
    """The effective Fact sheet for a run date: the Fact sheet file, read fresh by
    :func:`read_fact_sheet`, with every Fact change dated on or before the run date applied
    in date order, and in file order within a date. The Fact sheet file is never rewritten.

    Raises ClientFolderError as :func:`read_fact_sheet` does, and when a Fact changes file
    cannot be used: one that does not parse, or changes a Fact the Fact sheet does not have.
    """
    facts = {name: Fact(name, detail) for name, detail in read_fact_sheet(folder).items()}
    changes = []
    for dated, path in _fact_changes_files(folder, run_date):
        text = _read_text(path)
        if not text.strip():
            continue
        for name, detail in _parse_facts(text, path, FACT_CHANGES_COLUMNS).items():
            if name not in facts:
                raise ClientFolderError(
                    path, f"changes the Fact {name!r}, which the Fact sheet does not have"
                )
            was = facts[name].detail
            changes.append(FactChange(dated=dated, fact=name, detail=detail, was=was))
            facts[name] = Fact(name, detail, changed_on=dated, was=was)
    return FactSheet(facts=tuple(facts.values()), changes=tuple(changes))


def read_inbox_dates(folder: Path) -> tuple[date, ...]:
    """The run date of every inbox folder the Client has, oldest first: each folder under its
    inbox named as a date (YYYY-MM-DD). Anything else there is not an inbox."""
    inbox = folder / INBOX_DIR
    if not inbox.is_dir():
        return ()
    return tuple(sorted(dated for day in inbox.iterdir() if (dated := _inbox_date(day))))


def _inbox_date(day: Path) -> date | None:
    """The date an inbox folder is named as, written exactly as a run reads it."""
    if not day.is_dir():
        return None
    try:
        dated = date.fromisoformat(day.name)
    except ValueError:
        return None
    return dated if dated.isoformat() == day.name else None


def _fact_changes_files(folder: Path, run_date: date) -> list[tuple[date, Path]]:
    """Each inbox's Fact changes file dated on or before the run date, oldest first."""
    inbox = folder / INBOX_DIR
    if not inbox.is_dir():
        return []
    found = []
    for day in inbox.iterdir():
        try:
            dated = date.fromisoformat(day.name)
        except ValueError:
            continue
        if dated <= run_date and (day / FACT_CHANGES_FILE).is_file():
            found.append((dated, day / FACT_CHANGES_FILE))
    return sorted(found)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ClientFolderError(path, "not UTF-8 text") from None
    except OSError as error:
        raise ClientFolderError(path, f"cannot be read: {error.strerror}") from None


def _parse_facts(text: str, path: Path, columns: tuple[str, str]) -> dict[str, str]:
    """Every Fact named in the first of ``columns`` with its detail in the second, refusing
    anything that would lose or blur one: a detail cut short by an unquoted comma, a blank name
    or detail, or a Fact given twice."""
    fact_column, detail_column = columns
    reader = csv.DictReader(io.StringIO(text), strict=True)
    facts: dict[str, str] = {}
    try:
        header = reader.fieldnames or []
        missing = [column for column in columns if column not in header]
        if missing:
            raise ClientFolderError(path, f"no column {', '.join(map(repr, missing))}")
        for row in reader:
            line = reader.line_num
            if None in row:
                raise ClientFolderError(
                    path,
                    f"line {line} has more fields than the header; "
                    "a detail holding a comma must be in double quotes",
                )
            name, detail = (row[fact_column] or "").strip(), (row[detail_column] or "").strip()
            if not name:
                raise ClientFolderError(path, f"line {line} has no fact")
            if not detail:
                raise ClientFolderError(path, f"line {line} has no {detail_column}")
            if name in facts:
                raise ClientFolderError(path, f"line {line} repeats the Fact {name!r}")
            facts[name] = detail
    except csv.Error as error:
        raise ClientFolderError(path, f"not valid CSV: line {reader.line_num}: {error}") from None
    return facts


def write_alert(folder: Path, run_id: int, run_date: date, error: ClientFolderError) -> Alert:
    """Write the alert for a stopped run to the Client's alerts folder."""
    return _write_alert(
        folder,
        f"run-{run_id}",
        f"Run of {run_date.isoformat()} stopped before drafting anything.",
        run_date,
        error,
    )


def write_refusal_alert(
    folder: Path, request: str, run_date: date, error: ClientFolderError
) -> Alert:
    """Write the alert for a person's request refused on a Client file, such as drafting from a
    Hand-off without a Fact sheet, to the Client's alerts folder: the same alert a run that
    stopped on the file writes. ``request`` names it, such as ``hand-off-7``; ``run_date`` is
    the run date the file was read as at."""
    return _write_alert(
        folder, request, f"Request {request} refused before drafting anything.", run_date, error
    )


def _write_alert(
    folder: Path, name: str, heading: str, run_date: date, error: ClientFolderError
) -> Alert:
    alerts = folder / ALERTS_DIR
    alerts.mkdir(exist_ok=True)
    file = alerts / f"{run_date.isoformat()}-{name}.txt"
    file.write_text(
        f"{heading}\nRun date: {run_date.isoformat()}\nPath: {shown_path(error.path)}\n"
        f"Cause: {error.cause}\n",
        encoding="utf-8",
    )
    return Alert(path=error.path, cause=error.cause, file=file)


def write_report(folder: Path, run_id: int, run_date: date, text: str) -> Path:
    """Write a run's report to the Client's reports folder, named by the run and its date."""
    reports = folder / REPORTS_DIR
    reports.mkdir(exist_ok=True)
    file = reports / f"run-{run_id}-{run_date.isoformat()}.txt"
    file.write_text(text, encoding="utf-8", newline="\n")
    return file


@contextmanager
def fact_sheet_moved_aside(folder: Path) -> Iterator[None]:
    """Move the Client's Fact sheet file aside, beside itself, for the length of the block, and
    put it back afterwards, whatever happens. A Fact sheet that is missing already has nothing
    to move aside or put back."""
    fact_sheet = folder / FACT_SHEET_FILE
    aside = folder / MOVED_ASIDE
    moved = fact_sheet.exists()
    if moved:
        fact_sheet.rename(aside)
    try:
        yield
    finally:
        if moved:
            aside.replace(fact_sheet)


def put_back_fact_sheet(folder: Path) -> None:
    """Put back a Fact sheet that a block of ``fact_sheet_moved_aside`` left aside, as a crash in
    it would. With another Fact sheet in its place, which to keep is a person's call: refused."""
    aside = folder / MOVED_ASIDE
    if not aside.exists():
        return
    fact_sheet = folder / FACT_SHEET_FILE
    if fact_sheet.exists():
        raise RefusedError(
            f"A Fact sheet moved aside by an earlier run is still at {aside}, and there is "
            f"another at {fact_sheet}: keep the right one, delete the other, and try again"
        )
    aside.rename(fact_sheet)


def erase_written_files(folder: Path) -> None:
    """Delete what runs and approvals wrote into the Client folder: its Outbox file, its alerts
    and its run reports. The Client's own files are never touched."""
    for name in WRITTEN_BY_RUNS:
        written = folder / name
        if written.is_dir():
            shutil.rmtree(written, ignore_errors=True)
        else:
            written.unlink(missing_ok=True)


def append_to_outbox_file(folder: Path, entry: OutboxEntry) -> None:
    """Append an approved Draft to the Client's Outbox file: one JSON object per line.

    The file is for a separate sender to pick up later. Nothing here sends anything.
    """
    line = json.dumps(
        {
            "draft_id": entry.draft_id,
            "thread": entry.thread,
            "business": entry.business,
            "recipient": entry.recipient,
            "subject": entry.subject,
            "text": entry.text,
            "approved_at": entry.approved_at.isoformat(),
        },
        ensure_ascii=False,
    )
    with (folder / OUTBOX_FILE).open("a", encoding="utf-8", newline="\n") as file:
        file.write(line + "\n")


def read_inbox(client: Client, run_date: date) -> Inbox:
    """The Prospects and replies that arrived for a run date. Either file may be absent.

    Raises ClientFolderError, naming the file and the problem, for a file that does not parse.
    """
    return read_inbox_files(client.folder, client.rules.columns, run_date)


def read_inbox_files(folder: Path, columns: Mapping[str, str], run_date: date) -> Inbox:
    """What :func:`read_inbox` reads, from the Client folder ``folder`` with the column mapping
    ``columns``: the Prospects and replies that arrived for a run date."""
    return Inbox(
        prospects=read_business_list(folder, columns, run_date),
        replies=_read_replies(folder / INBOX_DIR / run_date.isoformat() / REPLIES_FILE),
    )


def read_business_list(
    folder: Path, columns: Mapping[str, str], run_date: date
) -> tuple[Prospect, ...]:
    """The Prospects of a run date's business list, as a run reads them with the column mapping
    ``columns``; none when the date has no list. Raises ClientFolderError naming the list and a
    column the mapping names that it does not have."""
    return _read_prospects(folder / INBOX_DIR / run_date.isoformat() / PROSPECTS_FILE, columns)


class _FieldRuleEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str
    field: str
    operator: str
    value: str | list[str] | None = None
    reason: str
    withdraws_queued_draft: bool = True


class _JudgementRuleEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    rule: _Text


class _FirstEmailEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    leave_out_facts: list[_Text] = []


class _DraftChecksEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    promise_wording: list[_Text] = []


class _StopsEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    keywords: list[_Text] = []


class _HandoffsEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    topics: list[_Text] = []


class _RulesFile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    columns: dict[str, str]
    field_rules: list[_FieldRuleEntry] = []
    judgement_rules: list[_JudgementRuleEntry] = []
    first_email: _FirstEmailEntry = _FirstEmailEntry()
    draft_checks: _DraftChecksEntry = _DraftChecksEntry()
    stops: _StopsEntry = _StopsEntry()
    handoffs: _HandoffsEntry = _HandoffsEntry()


def _load_rules(path: Path) -> Rules:
    return _rules_from(_read_toml(path), path)


def _rules_from(data: dict[str, Any], path: Path) -> Rules:
    parsed = _validate(_RulesFile, data, path)
    missing = [name for name in REQUIRED_FIELDS if name not in parsed.columns]
    if missing:
        raise ClientFolderError(path, f"[columns] must map {', '.join(missing)}")
    return Rules(
        columns=parsed.columns,
        field_rules=tuple(_field_rule(entry, parsed.columns, path) for entry in parsed.field_rules),
        judgement_rules=tuple(entry.rule for entry in parsed.judgement_rules),
        first_email_leaves_out=tuple(parsed.first_email.leave_out_facts),
        promise_wording=tuple(parsed.draft_checks.promise_wording),
        stop_keywords=tuple(parsed.stops.keywords),
        handoff_topics=tuple(parsed.handoffs.topics),
    )


def _field_rule(entry: _FieldRuleEntry, columns: Mapping[str, str], path: Path) -> FieldRule:
    if entry.field not in columns:
        raise ClientFolderError(
            path,
            f"field rule {entry.name!r} uses field {entry.field!r}, which [columns] does not map",
        )
    try:
        check = build_check(entry.operator, entry.value)
    except ValueError as error:
        raise ClientFolderError(path, f"field rule {entry.name!r}: {error}") from None
    return FieldRule(
        name=entry.name,
        field=entry.field,
        check=check,
        reason=entry.reason,
        operator=Operator(entry.operator),
        value=entry.value,
        withdraws_queued_draft=entry.withdraws_queued_draft,
    )


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except FileNotFoundError:
        raise ClientFolderError(path, "file is missing") from None
    except tomllib.TOMLDecodeError as error:
        raise ClientFolderError(path, f"not valid TOML: {error}") from None


def _parse_toml(text: str, path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ClientFolderError(path, f"not valid TOML: {error}") from None


def _validate[M: BaseModel](model: type[M], data: dict[str, Any], path: Path) -> M:
    try:
        return model.model_validate(data)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in problem['loc'])}: {problem['msg']}"
            for problem in error.errors()
        )
        raise ClientFolderError(path, problems) from None


#: A Skill file: frontmatter between ``---`` lines, then the body.
_SKILL_FILE = re.compile(r"---\n(.*?)\n---(?:\n(.*))?", re.DOTALL)
#: A Claude Skill's name: lower-case letters, digits and single hyphens.
_SKILL_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def _read_skill(path: Path) -> Skill:
    """A Skill file: frontmatter giving its name and description, then its body."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise ClientFolderError(path, "file is missing") from None
    return _parse_skill(text, path)


def _parse_skill(text: str, path: Path) -> Skill:
    match = _SKILL_FILE.fullmatch(text.replace("\r\n", "\n"))
    if match is None:
        raise ClientFolderError(path, "must start with frontmatter between '---' lines")
    frontmatter = {
        key.strip(): value.strip()
        for key, colon, value in (line.partition(":") for line in match[1].splitlines())
        if colon
    }
    name, description = frontmatter.get("name", ""), frontmatter.get("description", "")
    body = (match[2] or "").strip()
    if not _SKILL_NAME.fullmatch(name) or len(name) > 64:
        raise ClientFolderError(
            path, "the frontmatter needs a name of lower-case letters, digits and hyphens"
        )
    if not description or len(description) > 1024:
        raise ClientFolderError(path, "the frontmatter needs a description")
    if not body:
        raise ClientFolderError(path, "there is nothing after the frontmatter")
    return Skill(name=name, description=description, body=body)


def _read_prospects(path: Path, columns: Mapping[str, str]) -> tuple[Prospect, ...]:
    if not path.exists():
        return ()
    rows = _read_csv(path, list(columns.values()))
    return tuple(Prospect({name: row[column] for name, column in columns.items()}) for row in rows)


def _read_replies(path: Path) -> tuple[Reply, ...]:
    """Every reply in a replies file, in file order. A repeat of a Thread and time is told
    apart by a number, so each reply has its own identifier."""
    if not path.exists():
        return ()
    replies = []
    seen: Counter[str] = Counter()
    for number, row in enumerate(_read_csv(path, list(REPLY_COLUMNS)), 1):
        try:
            received_at = datetime.fromisoformat(row["received_at"])
        except ValueError:
            received_at = None
        if received_at is None or received_at.utcoffset() is None:
            raise ClientFolderError(
                path,
                f"reply {number}: received_at {row['received_at']!r} is not a date and time "
                "with its UTC offset, such as 2027-01-04T09:30+10:00",
            )
        key = f"{row['thread']} {row['received_at']}"
        seen[key] += 1
        replies.append(
            Reply(
                id=key if seen[key] == 1 else f"{key} #{seen[key]}",
                thread=row["thread"],
                received_at=received_at,
                message=row["message"],
            )
        )
    return tuple(replies)


def _read_csv(path: Path, columns: list[str], optional: Sequence[str] = ()) -> list[dict[str, str]]:
    """Every row of a CSV file, each value stripped. The named columns must be present; an
    optional column that is absent reads as blank."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, restval="")
        header = reader.fieldnames or []
        missing = [column for column in columns if column not in header]
        if missing:
            raise ClientFolderError(path, f"no column {', '.join(map(repr, missing))}")
        return [
            {
                **{column: (row[column] or "").strip() for column in columns},
                **{column: (row.get(column) or "").strip() for column in optional},
            }
            for row in reader
        ]
