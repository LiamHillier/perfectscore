"""Client loading: reads a Client folder into a validated object. All file reading is here."""

import csv
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from outreach.domain import Fact, Prospect
from outreach.rules import FieldRule, build_check

# The files of a Client folder.
IDENTITY_FILE = "identity.toml"
RULES_FILE = "rules.toml"
DO_NOT_CONTACT_FILE = "do-not-contact.csv"
FACT_SHEET_FILE = "fact-sheet.csv"
SKILL_FILE = "SKILL.md"
INBOX_DIR = "inbox"  # one folder per run date, named YYYY-MM-DD
PROSPECTS_FILE = "prospects.csv"

#: Fields the column mapping must name: the pipeline itself needs them.
REQUIRED_FIELDS = ("id", "business", "email")

type _Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ClientFolderError(Exception):
    """A file in a Client folder is missing or invalid. The message names the file and why."""


class Identity(BaseModel):
    """How the Client appears in every email, from its identity file."""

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
    #: Names of Facts the Writer is never shown when it writes a first email.
    first_email_leaves_out: frozenset[str]


@dataclass(frozen=True)
class Skill:
    """The Client's Skill: a Claude Skill file holding its business rules and tone."""

    name: str
    description: str
    #: Everything after the frontmatter: what the Writer writes under.
    body: str


@dataclass(frozen=True)
class Client:
    folder: Path
    identity: Identity
    rules: Rules
    skill: Skill
    #: Lower-cased email domains of the Businesses never to contact.
    do_not_contact: frozenset[str]


@dataclass(frozen=True)
class Inbox:
    """What arrived for one run date."""

    prospects: tuple[Prospect, ...]


def require_client_folder(folder: Path) -> Path:
    """The folder, if it is there. Raises ClientFolderError naming it if not."""
    if not folder.is_dir():
        raise ClientFolderError(f"{folder}: there is no Client folder here")
    return folder


def load_client(folder: Path) -> Client:
    """Read and validate a Client folder. Raises ClientFolderError naming the problem."""
    require_client_folder(folder)
    return Client(
        folder=folder,
        identity=_validate(Identity, _read_toml(folder / IDENTITY_FILE), folder / IDENTITY_FILE),
        rules=_load_rules(folder / RULES_FILE),
        skill=_read_skill(folder / SKILL_FILE),
        do_not_contact=_read_do_not_contact(folder / DO_NOT_CONTACT_FILE),
    )


def read_inbox(client: Client, run_date: date) -> Inbox:
    """The Prospects that arrived for a run date. A date with no inbox has none."""
    path = client.folder / INBOX_DIR / run_date.isoformat() / PROSPECTS_FILE
    return Inbox(prospects=_read_prospects(path, client.rules.columns))


def read_fact_sheet(client: Client) -> tuple[Fact, ...]:
    """The Client's Fact sheet, in file order. Read fresh from the file every time."""
    path = client.folder / FACT_SHEET_FILE
    if not path.exists():
        raise ClientFolderError(f"{path}: file is missing")
    return tuple(Fact(row["fact"], row["detail"]) for row in _read_csv(path, ["fact", "detail"]))


class _FieldRuleEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str
    field: str
    operator: str
    value: str | list[str] | None = None
    reason: str


class _JudgementRuleEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    rule: _Text


class _FirstEmailEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    leave_out_facts: list[_Text] = []


class _RulesFile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    columns: dict[str, str]
    field_rules: list[_FieldRuleEntry] = []
    judgement_rules: list[_JudgementRuleEntry] = []
    first_email: _FirstEmailEntry = _FirstEmailEntry()


def _load_rules(path: Path) -> Rules:
    parsed = _validate(_RulesFile, _read_toml(path), path)
    missing = [name for name in REQUIRED_FIELDS if name not in parsed.columns]
    if missing:
        raise ClientFolderError(f"{path}: [columns] must map {', '.join(missing)}")
    return Rules(
        columns=parsed.columns,
        field_rules=tuple(_field_rule(entry, parsed.columns, path) for entry in parsed.field_rules),
        judgement_rules=tuple(entry.rule for entry in parsed.judgement_rules),
        first_email_leaves_out=frozenset(parsed.first_email.leave_out_facts),
    )


def _field_rule(entry: _FieldRuleEntry, columns: Mapping[str, str], path: Path) -> FieldRule:
    if entry.field not in columns:
        raise ClientFolderError(
            f"{path}: field rule {entry.name!r} uses field {entry.field!r}, "
            "which [columns] does not map"
        )
    try:
        check = build_check(entry.operator, entry.value)
    except ValueError as error:
        raise ClientFolderError(f"{path}: field rule {entry.name!r}: {error}") from None
    return FieldRule(name=entry.name, field=entry.field, check=check, reason=entry.reason)


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except FileNotFoundError:
        raise ClientFolderError(f"{path}: file is missing") from None
    except tomllib.TOMLDecodeError as error:
        raise ClientFolderError(f"{path}: not valid TOML: {error}") from None


def _validate[M: BaseModel](model: type[M], data: dict[str, Any], path: Path) -> M:
    try:
        return model.model_validate(data)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in problem['loc'])}: {problem['msg']}"
            for problem in error.errors()
        )
        raise ClientFolderError(f"{path}: {problems}") from None


#: A Skill file: frontmatter between ``---`` lines, then the body.
_SKILL_FILE = re.compile(r"---\n(.*?)\n---(?:\n(.*))?", re.DOTALL)
#: A Claude Skill's name: lower-case letters, digits and single hyphens.
_SKILL_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def _read_skill(path: Path) -> Skill:
    """A Skill file: frontmatter giving its name and description, then its body."""
    try:
        text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    except FileNotFoundError:
        raise ClientFolderError(f"{path}: file is missing") from None
    match = _SKILL_FILE.fullmatch(text)
    if match is None:
        raise ClientFolderError(f"{path}: must start with frontmatter between '---' lines")
    frontmatter = {
        key.strip(): value.strip()
        for key, colon, value in (line.partition(":") for line in match[1].splitlines())
        if colon
    }
    name, description = frontmatter.get("name", ""), frontmatter.get("description", "")
    body = (match[2] or "").strip()
    if not _SKILL_NAME.fullmatch(name) or len(name) > 64:
        raise ClientFolderError(
            f"{path}: the frontmatter needs a name of lower-case letters, digits and hyphens"
        )
    if not description or len(description) > 1024:
        raise ClientFolderError(f"{path}: the frontmatter needs a description")
    if not body:
        raise ClientFolderError(f"{path}: there is nothing after the frontmatter")
    return Skill(name=name, description=description, body=body)


def _read_do_not_contact(path: Path) -> frozenset[str]:
    if not path.exists():
        raise ClientFolderError(f"{path}: file is missing")
    rows = _read_csv(path, ["email_domain"])
    return frozenset(domain for row in rows if (domain := row["email_domain"].lower()))


def _read_prospects(path: Path, columns: Mapping[str, str]) -> tuple[Prospect, ...]:
    if not path.exists():
        return ()
    rows = _read_csv(path, list(columns.values()))
    return tuple(Prospect({name: row[column] for name, column in columns.items()}) for row in rows)


def _read_csv(path: Path, columns: list[str]) -> list[dict[str, str]]:
    """Every row of a CSV file, each value stripped. The named columns must be present."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, restval="")
        missing = [column for column in columns if column not in (reader.fieldnames or [])]
        if missing:
            raise ClientFolderError(f"{path}: no column {', '.join(map(repr, missing))}")
        return [{column: (row[column] or "").strip() for column in columns} for row in reader]
