"""The Client's setup: what the pipeline works from, read from the Client's folder each time it
is asked for, and changed only by writing the Client's files.

Each part is read on its own, so a file that fails validation hides only its own part: it is
reported with the path and cause a run would stop with, and the rest still shows.

The rules, the identity and the Skill are saved as a person edits them: each is written as its
file's text, with the file's explanatory comments, and read back with the reader a run uses
before it replaces the file. One that fails is refused with the message a run would stop with,
and nothing is written. A save takes effect from the next run; no run's record changes.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path

from outreach.client import (
    IDENTITY_FILE,
    RULES_FILE,
    SKILL_FILE,
    ClientFolderError,
    Identity,
    Rules,
    Skill,
    parse_identity,
    parse_rules,
    parse_skill,
    read_business_list,
    read_do_not_contact_list,
    read_fact_sheet,
    read_fact_sheet_in_force,
    read_identity,
    read_inbox_dates,
    read_rules,
    read_skill,
    replace_file,
    require_client_folder,
)
from outreach.domain import Fact
from outreach.memory import dates_decided
from outreach.reads import list_runs, list_suppressions
from outreach.rules import GUARANTEES, RuleValue
from outreach.simulation import changing_files


@dataclass(frozen=True)
class SetupFieldRule:
    """A Field rule as the rules file writes it."""

    name: str
    #: The field it checks, by the name the rules use.
    field: str
    #: One of the fixed operators, spelt as the rules file writes it.
    operator: str
    #: A list, one value, or none, as the operator takes.
    value: RuleValue
    #: The one-line reason for a skip; ``{value}`` becomes the Prospect's value for the field.
    reason: str
    #: Whether a later list's row failing it withdraws its Business's waiting Draft.
    withdraws_queued_draft: bool = True


@dataclass(frozen=True)
class SetupColumn:
    """One line of the column mapping: which column of the Prospect list holds a field."""

    #: The field's name, as the rules use it.
    field: str
    #: The column's heading in the Prospect list.
    column: str


@dataclass(frozen=True)
class SetupRules:
    """The Client's rules file, as a person edits it."""

    #: The column mapping, in file order. A field mapped twice fails the run's reader.
    columns: tuple[SetupColumn, ...]
    #: In file order, which is the order they run in.
    field_rules: tuple[SetupFieldRule, ...]
    #: Plain sentences the Decider applies, in file order.
    judgement_rules: tuple[str, ...]
    #: Names of Facts the Writer is never shown when it writes a first email, in file order.
    first_email_leaves_out: tuple[str, ...]
    #: What a reply may ask about that always goes to a person.
    handoff_topics: tuple[str, ...]
    #: Words that make a reply a Stop without a model call.
    stop_keywords: tuple[str, ...]
    #: Wording no Draft may use: a Draft that does fails its code check.
    promise_wording: tuple[str, ...]


@dataclass(frozen=True)
class SetupIdentity:
    """The identity file's lines as a person edits them, checked only when saved. A blank
    tagline is none."""

    name: str
    sender_name: str
    sign_off: str
    unsubscribe_line: str
    first_email_subject: str
    tagline: str | None = None


@dataclass(frozen=True)
class SetupFactSheet:
    """The Fact sheet in force: the Fact sheet file with every Fact change dated on or before
    the latest run's date applied. The file itself is never rewritten."""

    #: The date of the latest run, which it is in force for. None before the first run, when
    #: it is the Fact sheet file as it stands.
    as_at: date | None
    #: In Fact sheet order, each changed one with the date of its change and its detail before.
    facts: tuple[Fact, ...]


class NeverContactSource(StrEnum):
    """Why a Business must never be contacted."""

    #: The Client's do-not-contact list, as supplied.
    DO_NOT_CONTACT_LIST = "do-not-contact list"
    #: It asked not to be, in a reply: a Stop, which is permanent.
    STOP = "stop"


@dataclass(frozen=True)
class NeverContact:
    """A Business that must never be contacted, by its lower-cased email domain."""

    domain: str
    source: NeverContactSource
    #: Since when: the date the do-not-contact list gives, or the run date of the run that
    #: read the Stop. None when the list gives no date.
    since: date | None
    #: For a Stop: the Business, its Thread, and the reply that asked.
    business: str | None = None
    thread: str | None = None
    reply: str | None = None


class SetupPart(StrEnum):
    """A part of the setup, each read from its own file or files."""

    IDENTITY = "identity"
    SKILL = "skill"
    RULES = "rules"
    #: The Fact sheet file, and the Fact changes files applied to it.
    FACT_SHEET = "fact sheet"
    DO_NOT_CONTACT_LIST = "do-not-contact list"


@dataclass(frozen=True)
class SetupProblem:
    """A Client file a run would stop on: the file and the cause, as the run's alert gives
    them, and the part of the setup it leaves out."""

    part: SetupPart
    path: Path
    cause: str


@dataclass(frozen=True)
class Setup:
    """What the pipeline works from for one Client, as its folder holds it now. A part is None
    when its file fails validation; ``problems`` says why."""

    identity: Identity | None
    #: The Skill the Writer loads on every Draft, as its file gives it.
    skill: Skill | None
    rules: SetupRules | None
    #: Fixed in code for every Client: no file and no setting switches one off.
    guarantees: tuple[str, ...]
    fact_sheet: SetupFactSheet | None
    #: The do-not-contact list in file order, then the Businesses Suppressed by a Stop, in the
    #: order Suppressed.
    never_contact: tuple[NeverContact, ...]
    #: Every file a run would stop on, in the order of the parts above.
    problems: tuple[SetupProblem, ...]


def read_setup(client_folder: Path) -> Setup:
    """The Client's setup, read fresh from its folder: its identity, Skill, rules, the
    Guarantees, the Fact sheet in force for its latest run, and every Business never to contact.

    Raises ClientFolderError only when there is no Client folder.
    """
    folder = require_client_folder(client_folder)
    problems: list[SetupProblem] = []

    def part[T](name: SetupPart, read: Callable[[], T]) -> T | None:
        try:
            return read()
        except ClientFolderError as error:
            problems.append(SetupProblem(name, error.path, error.cause))
            return None

    identity = part(SetupPart.IDENTITY, lambda: read_identity(folder))
    skill = part(SetupPart.SKILL, lambda: read_skill(folder))
    rules = part(SetupPart.RULES, lambda: _rules(folder))
    fact_sheet = part(SetupPart.FACT_SHEET, lambda: _fact_sheet_in_force(folder))
    listed = part(SetupPart.DO_NOT_CONTACT_LIST, lambda: _do_not_contact_list(folder))
    return Setup(
        identity=identity,
        skill=skill,
        rules=rules,
        guarantees=GUARANTEES,
        fact_sheet=fact_sheet,
        never_contact=(listed or ()) + _stopped(folder),
        problems=tuple(problems),
    )


def _rules(folder: Path) -> SetupRules:
    return _as_setup_rules(read_rules(folder))


def _as_setup_rules(rules: Rules) -> SetupRules:
    return SetupRules(
        columns=tuple(SetupColumn(field, column) for field, column in rules.columns.items()),
        field_rules=tuple(
            SetupFieldRule(
                name=rule.name,
                field=rule.field,
                operator=rule.operator,
                value=rule.value,
                reason=rule.reason,
                withdraws_queued_draft=rule.withdraws_queued_draft,
            )
            for rule in rules.field_rules
        ),
        judgement_rules=rules.judgement_rules,
        first_email_leaves_out=rules.first_email_leaves_out,
        handoff_topics=rules.handoff_topics,
        stop_keywords=rules.stop_keywords,
        promise_wording=rules.promise_wording,
    )


# --- Saving the rules, the identity and the Skill ---------------------------------------------


def save_rules(client_folder: Path, rules: SetupRules) -> SetupRules:
    """Write the Client's rules file from ``rules``, with its explanatory comments, and return the
    rules as a run will now read them.

    Refused, with the reason, while a run of the Client is going. Raises ClientFolderError, with
    the path and cause a run would stop with, when the file would fail the run's reader (a Field
    rule's field not mapped, an operator not in the fixed set, a value the operator does not
    take, a required field not mapped), or when a business list on a date not yet run lacks a
    column the mapping names, as the run of that date would read it; then nothing is written.
    """
    folder = require_client_folder(client_folder)
    with changing_files(folder):
        path = folder / RULES_FILE
        text = checked_rules_text(_client_name(folder), rules, path)
        columns = parse_rules(text, path).columns
        decided = dates_decided(folder)
        for run_date in read_inbox_dates(folder):
            if run_date not in decided:
                read_business_list(folder, columns, run_date)
        replace_file(path, text)
        return _rules(folder)


def save_identity(client_folder: Path, identity: SetupIdentity) -> Identity:
    """Write the Client's identity file from ``identity``, with its explanatory comments, and
    return the identity as a run will now read it. Each line is kept as given, without the space
    around it.

    Refused, with the reason, while a run of the Client is going. Raises ClientFolderError, with
    the path and cause a run would stop with, when a required line is blank; then nothing is
    written.
    """
    folder = require_client_folder(client_folder)
    with changing_files(folder):
        path = folder / IDENTITY_FILE
        replace_file(path, checked_identity_text(identity, path))
        return read_identity(folder)


def save_skill(client_folder: Path, skill: Skill) -> Skill:
    """Write the Client's Skill file from ``skill``: its name and description as frontmatter,
    then its body. Returns the Skill as the Writer will now load it.

    Refused, with the reason, while a run of the Client is going. Raises ClientFolderError, with
    the path and cause a run would stop with, when the file would fail the run's reader (a name
    that is not lower-case letters, digits and hyphens, a blank description or body); then
    nothing is written.
    """
    folder = require_client_folder(client_folder)
    with changing_files(folder):
        path = folder / SKILL_FILE
        replace_file(path, checked_skill_text(skill, path))
        return read_skill(folder)


# Each file's text, checked as the run's reader would read it at ``path``: what the saves above
# write, and what a new Client's folder is made from. Each raises ClientFolderError naming
# ``path``, with the cause a run would stop with.


def checked_rules_text(client_name: str, rules: SetupRules, path: Path) -> str:
    """The text of a rules file holding ``rules``, once the run's reader accepts it."""
    text = rules_file_text(client_name, rules)
    parse_rules(text, path)
    return text


def checked_identity_text(identity: SetupIdentity, path: Path) -> str:
    """The text of an identity file holding ``identity``, once the run's reader accepts it."""
    text = identity_file_text(identity)
    parse_identity(text, path)
    return text


def checked_skill_text(skill: Skill, path: Path) -> str:
    """The text of a Skill file holding ``skill``, once the Writer's reader would load it as
    given."""
    text = skill_file_text(skill)
    if parse_skill(text, path) != _trimmed_skill(skill):
        raise ClientFolderError(path, "the name and the description must each be one line")
    return text


def _client_name(folder: Path) -> str:
    """The Client's name for its rules file's heading: its identity's, or its folder's while its
    identity file cannot be read."""
    try:
        return read_identity(folder).name
    except ClientFolderError:
        return folder.name


def _trimmed_skill(skill: Skill) -> Skill:
    return Skill(skill.name.strip(), skill.description.strip(), skill.body.strip())


# --- The files' text ----------------------------------------------------------------------------
# Each file is written with the comments that explain it to a person editing it by hand, so a
# file saved from the dashboard reads the same as one made by hand, and a save changes only the
# lines the person changed.

#: A line holding a list longer than this is written one item to a line.
_LINE_LENGTH = 100

_COLUMNS_NOTE = """\
# Which column of the Prospect list holds each field. The left side is the field name
# the rules below use; the right side is the column heading in prospects.csv.
# id, business and email are required. notes is optional and is never shown to the Writer.
[columns]"""

_FIELD_RULES_NOTE = """\
# Field rules. Each is checked against every new Prospect, in the order written here.
# The first one a Prospect fails decides its skip; every one it fails is recorded.
#
#   name      what the rule is called in decisions and reports
#   field     a field named in [columns] above
#   operator  one of: "is one of", "is not one of", "in ranges", "equals", "is not empty"
#   value     a list for "is one of", "is not one of" and "in ranges" (ranges like "1000-1999",
#             both ends included); one value for "equals"; none for "is not empty".
#             Text is compared ignoring case and surrounding space.
#   reason    the one-line reason for a skip; {value} becomes the Prospect's value for the field
#   withdraws_queued_draft
#             optional, true unless written. When a later list has a row for a Business with
#             a Draft waiting, and the row fails this rule, that Draft is withdrawn. Write
#             false for a rule about the contact rather than the Business itself, so another
#             contact at the same Business failing it withdraws nothing."""

_JUDGEMENT_RULES_NOTE = """\
# Judgement rules. Each is one plain sentence. The Decider is given every one, in this order,
# for each Prospect that passes the Field rules above, and names the one it applied.
# A rule that fits none of the Field rule operators goes here."""

_FIRST_EMAIL_NOTE = """\
# First emails. A first email is never written from the Facts named here: the Writer is not
# shown them, so a later change to one of them can't make a first email already sent wrong.
# Names as the Fact sheet gives them.
[first_email]"""

_DRAFT_CHECKS_NOTE = """\
# Draft checks. Code checks every Draft before the Reviewer sees it: it must name the Client,
# carry the unsubscribe line and ask for no customer's personal or credit details, and it must
# use none of the promise wording below. A Draft that fails goes to a person, not the queue.
# Each entry is a phrase, matched as whole words ignoring case and spacing, so "we guarantee"
# catches "We guarantee" but not "we never guarantee" or "we can't guarantee".
[draft_checks]"""

_HANDOFFS_NOTE = """\
# Hand-off topics. A reply asking about any of these always goes to a person as a Hand-off:
# it is never answered from the Fact sheet, even when the Fact sheet seems to cover it.
[handoffs]"""

_STOPS_NOTE = """\
# Stops. A reply holding any of these words or phrases is a Stop, caught in code before any
# model is asked: its Business is Suppressed for good and nothing is drafted in answer.
# Each is matched as whole words, ignoring case. The Decider still reads every other reply
# and catches a Stop in any other wording. Removing a keyword never lifts a Stop.
[stops]"""


def rules_file_text(client_name: str, rules: SetupRules) -> str:
    """The text of a rules file holding ``rules``, with the comments that explain each part.
    Nothing is checked here: read it with the run's reader to check it."""
    blocks = [
        f"# {_possessive(client_name)} rules.",
        "\n".join(
            [
                _COLUMNS_NOTE,
                *(f"{_key(mapped.field)} = {_string(mapped.column)}" for mapped in rules.columns),
            ]
        ),
        _FIELD_RULES_NOTE,
        *(_field_rule_text(rule) for rule in rules.field_rules),
        _JUDGEMENT_RULES_NOTE,
        *(f"[[judgement_rules]]\nrule = {_string(rule)}" for rule in rules.judgement_rules),
        f"{_FIRST_EMAIL_NOTE}\n{_list('leave_out_facts', rules.first_email_leaves_out)}",
        f"{_DRAFT_CHECKS_NOTE}\n{_list('promise_wording', rules.promise_wording)}",
        f"{_HANDOFFS_NOTE}\n{_list('topics', rules.handoff_topics)}",
        f"{_STOPS_NOTE}\n{_list('keywords', rules.stop_keywords)}",
    ]
    return "\n\n".join(blocks) + "\n"


def _field_rule_text(rule: SetupFieldRule) -> str:
    lines = [
        "[[field_rules]]",
        f"name = {_string(rule.name)}",
        f"field = {_string(rule.field)}",
        f"operator = {_string(rule.operator)}",
    ]
    if isinstance(rule.value, str):
        lines.append(f"value = {_string(rule.value)}")
    elif rule.value is not None:
        lines.append(_list("value", rule.value))
    lines.append(f"reason = {_string(rule.reason)}")
    if not rule.withdraws_queued_draft:
        lines.append("withdraws_queued_draft = false")
    return "\n".join(lines)


def identity_file_text(identity: SetupIdentity) -> str:
    """The text of an identity file holding ``identity``, each line without the space around it,
    with the comments that explain each. Nothing is checked here: read it with the run's reader
    to check it."""
    name = identity.name.strip()
    blocks = [
        f"# How {name} appears. Code uses each line exactly as written here.",
        f"# The Client's name as it must appear in every email.\nname = {_string(name)}",
        "# Who the email is from, and how it is signed.\n"
        f"sender_name = {_string(identity.sender_name.strip())}\n"
        f"sign_off = {_string(identity.sign_off.strip())}",
        "# Added by code to the end of every Draft, word for word.\n"
        f"unsubscribe_line = {_string(identity.unsubscribe_line.strip())}",
        """# The subject of every first email. Replies use "Re: " and the Thread's subject.\n"""
        f"first_email_subject = {_string(identity.first_email_subject.strip())}",
    ]
    tagline = (identity.tagline or "").strip()
    if tagline:
        blocks.append(
            "# A short line shown under the Client's name on the dashboard.\n"
            f"tagline = {_string(tagline)}"
        )
    return "\n\n".join(blocks) + "\n"


def skill_file_text(skill: Skill) -> str:
    """The text of a Skill file: its name and description as frontmatter, then its body, each
    without the space around it. Nothing is checked here: read it with the run's reader to check
    it."""
    return (
        f"---\nname: {skill.name.strip()}\ndescription: {skill.description.strip()}\n---\n\n"
        f"{skill.body.strip()}\n"
    )


def _possessive(name: str) -> str:
    return f"{name}'" if name.endswith("s") else f"{name}'s"


#: A key TOML takes without quotes.
_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")
#: What a TOML literal string cannot hold, and a basic string holds only escaped.
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _key(name: str) -> str:
    return name if _BARE_KEY.fullmatch(name) else _string(name)


def _string(text: str) -> str:
    """A TOML string holding ``text`` exactly: in single quotes when it holds a double quote and
    can be written without escapes, otherwise in double quotes with every escape it needs."""
    if '"' in text and "'" not in text and not _CONTROL.search(text):
        return f"'{text}'"
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + _CONTROL.sub(_escape, escaped) + '"'


def _escape(match: re.Match[str]) -> str:
    character = match[0]
    named = {"\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r"}
    return named.get(character, f"\\u{ord(character):04x}")


def _list(key: str, items: Sequence[str]) -> str:
    """``key = [...]`` on one line when it fits, otherwise one item to a line."""
    strings = [_string(item) for item in items]
    one_line = f"{key} = [{', '.join(strings)}]"
    if len(one_line) <= _LINE_LENGTH:
        return one_line
    return "\n".join([f"{key} = [", *(f"    {string}," for string in strings), "]"])


def _fact_sheet_in_force(folder: Path) -> SetupFactSheet:
    """The Fact sheet as the latest run worked from it, read fresh from the Client's files."""
    as_at = max((run.run_date for run in list_runs(folder)), default=None)
    if as_at is None:
        facts = tuple(Fact(name, detail) for name, detail in read_fact_sheet(folder).items())
    else:
        facts = read_fact_sheet_in_force(folder, as_at).facts
    return SetupFactSheet(as_at=as_at, facts=facts)


def _do_not_contact_list(folder: Path) -> tuple[NeverContact, ...]:
    return tuple(
        NeverContact(entry.domain, NeverContactSource.DO_NOT_CONTACT_LIST, entry.added)
        for entry in read_do_not_contact_list(folder)
    )


def _stopped(folder: Path) -> tuple[NeverContact, ...]:
    return tuple(
        NeverContact(
            domain=suppression.domain,
            source=NeverContactSource.STOP,
            since=suppression.suppressed_on,
            business=suppression.business,
            thread=suppression.thread,
            reply=suppression.reply,
        )
        for suppression in list_suppressions(folder)
    )
