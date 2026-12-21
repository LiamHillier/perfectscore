"""Writing a Client's own files: each file's text, with the comments that explain it, and the one
checked way any of them changes.

A Client's own files are what a person writes and a run reads: its identity, Skill, rules, Fact
sheet, do-not-contact list and inbox dates. Every change to them, from Setup or from Create, is
made first in a candidate folder (a temporary copy of the Client's own files, or the new Client's
folder before it is renamed into place) and read back there with the readers a run uses. Only a
change they accept reaches the Client's folder; otherwise nothing is written, and the
ClientFolderError names the Client's own file and the cause a run would stop with. Every change is
refused while a run of the Client is going. No change touches memory, the Outbox file, alerts or
reports, so a change takes effect from the next run and every run's record stays as it was.
"""

import re
import shutil
import tempfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from outreach.client import (
    DO_NOT_CONTACT_FILE,
    FACT_SHEET_FILE,
    IDENTITY_FILE,
    INBOX_DIR,
    OWN_FILES,
    RULES_FILE,
    SKILL_FILE,
    ClientFolderError,
    InboxFile,
    Rules,
    Skill,
    inbox_file_path,
    read_business_list,
    read_do_not_contact_list,
    read_fact_sheet_in_force,
    read_identity,
    read_inbox_dates,
    read_inbox_files,
    read_rules,
    read_skill,
    replace_file,
    require_client_folder,
)
from outreach.client_setup import SetupFieldRule, SetupIdentity, SetupPart, SetupRules
from outreach.domain import RefusedError
from outreach.memory import dates_decided
from outreach.rules import OPERATORS, ValueKind, operators_taking
from outreach.simulation import changing_files

#: A change to a Client's own files, by path within its folder: text replaces a file whole and
#: word for word, None removes it.
type Changes = Mapping[str, str | None]


@dataclass(frozen=True)
class NewInboxFile:
    """An inbox file to add: a business list, Fact changes or replies, for one run date."""

    #: The run date it arrives on, which names its inbox folder. None until a person gives one;
    #: no file is written without one.
    run_date: date | None
    file: InboxFile
    #: Written word for word.
    text: str
    #: The day of the Brief it was read from, if it was; nothing is written from it.
    day: int | None = None
    #: The line over it in the Brief, such as its heading, if it was read from one; nothing is
    #: written from it.
    heading: str | None = None


# --- The one checked way a Client's own files change ---------------------------------------


def change_checked(client_folder: Path, changes: Changes, check: Callable[[Path], object]) -> None:
    """Make ``changes`` to the Client's own files once ``check`` accepts them in a candidate: a
    temporary copy of the Client's own files with the changes made, which ``check`` reads back
    with the readers a run uses.

    Raises what ``check`` raises, writing nothing: a ClientFolderError then names the Client's
    own file, not the candidate's. Refused, with the reason, while a run of the Client is going.
    """
    folder = require_client_folder(client_folder)
    with changing_files(folder), candidate_folder(copy_of=folder) as candidate:
        make_changes(candidate, changes)
        try:
            check(candidate)
        except ClientFolderError as error:
            if not error.path.is_relative_to(candidate):
                raise
            own = folder / error.path.relative_to(candidate)
            raise ClientFolderError(own, error.cause) from None
        make_changes(folder, changes)


@contextmanager
def candidate_folder(*, copy_of: Path | None = None, inside: Path | None = None) -> Iterator[Path]:
    """A temporary folder to make a change in and read it back with the run's readers: a copy of
    the Client's own files in ``copy_of``, or empty for a new Client. Made ``inside`` a folder,
    hidden, when given, so it can be renamed into place there. Removed afterwards, if still
    there."""
    folder = Path(tempfile.mkdtemp(prefix=".new-client-" if inside else "outreach-", dir=inside))
    try:
        if copy_of is not None:
            for name in OWN_FILES:
                source = copy_of / name
                if source.is_dir():
                    shutil.copytree(source, folder / name)
                elif source.is_file():
                    shutil.copy2(source, folder / name)
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def make_changes(folder: Path, changes: Changes) -> None:
    """Make ``changes`` in ``folder``: each file given text written whole, never half-written,
    and each given None removed, with its inbox date when that leaves the date no file."""
    for name, text in changes.items():
        path = folder / name
        if text is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            replace_file(path, text)
            continue
        path.unlink(missing_ok=True)
        day = path.parent
        if day.parent.name == INBOX_DIR and day.is_dir() and not any(day.iterdir()):
            day.rmdir()


# --- What each file is checked by: the readers a run uses ---------------------------------


def check_rules(folder: Path, dates: Iterable[date]) -> Rules:
    """The rules file in ``folder`` as a run reads it, with the business list of each of
    ``dates`` read with its column mapping, as the run of that date would read it."""
    rules = read_rules(folder)
    for run_date in dates:
        read_business_list(folder, rules.columns, run_date)
    return rules


def check_skill(folder: Path, given: Skill) -> Skill:
    """The Skill file in ``folder`` as the Writer loads it, which must be ``given`` as written:
    a name or description over two lines would not be."""
    skill = read_skill(folder)
    if skill != Skill(given.name.strip(), given.description.strip(), given.body.strip()):
        raise ClientFolderError(
            folder / SKILL_FILE, "the name and the description must each be one line"
        )
    return skill


def check_inbox_date(folder: Path, run_date: date, *, fact_changes: bool) -> None:
    """An inbox date in ``folder`` as a run of it reads it: its business list with the rules'
    column mapping and its replies; and, with ``fact_changes``, its Fact changes applied to the
    Fact sheet."""
    read_inbox_files(folder, read_rules(folder).columns, run_date)
    if fact_changes:
        read_fact_sheet_in_force(folder, date.max)


#: How a date holding two files of one kind is said.
_TWO_FILES_OF_KIND = {
    InboxFile.BUSINESS_LIST: "two business lists",
    InboxFile.FACT_CHANGES: "two Fact changes files",
    InboxFile.REPLIES: "two replies files",
}


def already_an_inbox_date(run_date: date) -> str:
    """Why new files cannot be added on a date the Client already has."""
    return f"{run_date.isoformat()} is already an inbox date: change its files in its row"


def unwritable_inbox_files(files: Sequence[NewInboxFile]) -> dict[int, str]:
    """Why each inbox file that cannot be written cannot, by its place in ``files``: one with no
    date, and each after the first of its kind on one date."""
    problems: dict[int, str] = {}
    seen: set[tuple[date, InboxFile]] = set()
    for index, given in enumerate(files):
        if given.run_date is None:
            problems[index] = "It has no date: give the date it arrives on"
        elif (given.run_date, given.file) in seen:
            day = given.run_date.isoformat()
            problems[index] = f"{day} has {_TWO_FILES_OF_KIND[given.file]}: change the date of one"
        else:
            seen.add((given.run_date, given.file))
    return problems


# --- Saving from Setup ---------------------------------------------------------------------

#: The file each part of the setup is.
_FILE_OF = {
    SetupPart.IDENTITY: IDENTITY_FILE,
    SetupPart.SKILL: SKILL_FILE,
    SetupPart.RULES: RULES_FILE,
    SetupPart.FACT_SHEET: FACT_SHEET_FILE,
    SetupPart.DO_NOT_CONTACT_LIST: DO_NOT_CONTACT_FILE,
}


def save_rules(client_folder: Path, rules: SetupRules) -> None:
    """Write the Client's rules file from ``rules``, with its explanatory comments.

    Raises ClientFolderError, with the path and cause a run would stop with, writing nothing,
    when the file would fail the run's reader (a Field rule's field not mapped, an operator not
    in the fixed set, a value the operator does not take, a required field not mapped), or when
    a business list on a date not yet run lacks a column the mapping names, as the run of that
    date would read it. Refused, with the reason, while a run of the Client is going.
    """
    save_file_text(
        client_folder, SetupPart.RULES, rules_file_text(_client_name(client_folder), rules)
    )


def save_identity(client_folder: Path, identity: SetupIdentity) -> None:
    """Write the Client's identity file from ``identity``, with its explanatory comments, each
    line kept as given without the space around it.

    Raises ClientFolderError, with the path and cause a run would stop with, writing nothing,
    when a required line is blank. Refused, with the reason, while a run of the Client is going.
    """
    save_file_text(client_folder, SetupPart.IDENTITY, identity_file_text(identity))


def save_skill(client_folder: Path, skill: Skill) -> None:
    """Write the Client's Skill file from ``skill``: its name and description as frontmatter,
    then its body.

    Raises ClientFolderError, with the path and cause a run would stop with, writing nothing,
    when the Writer could not load it as given (a name that is not lower-case letters, digits
    and hyphens, a blank description or body, a name or description over two lines). Refused,
    with the reason, while a run of the Client is going.
    """
    change_checked(
        client_folder,
        {SKILL_FILE: skill_file_text(skill)},
        lambda folder: check_skill(folder, skill),
    )


def save_file_text(client_folder: Path, part: SetupPart, text: str) -> None:
    """Replace the file of one part of the Client's setup with ``text``, word for word: how a
    file a run would stop on is fixed. It is checked as a run reads it: the rules with every
    business list on a date not yet run, the Fact sheet with every inbox date's Fact changes
    applied.

    Raises ClientFolderError, with the path and cause a run would stop with, writing nothing.
    Refused, with the reason, while a run of the Client is going.
    """
    folder = require_client_folder(client_folder)
    change_checked(folder, {_FILE_OF[part]: text}, _check_of(folder, part))


def _check_of(folder: Path, part: SetupPart) -> Callable[[Path], object]:
    """How the file of ``part`` is read back in a candidate of the Client's ``folder``."""
    match part:
        case SetupPart.IDENTITY:
            return read_identity
        case SetupPart.SKILL:
            return read_skill
        case SetupPart.RULES:
            return lambda candidate: check_rules(candidate, _dates_not_run(folder))
        case SetupPart.FACT_SHEET:
            return lambda candidate: read_fact_sheet_in_force(candidate, date.max)
        case SetupPart.DO_NOT_CONTACT_LIST:
            return read_do_not_contact_list


def _dates_not_run(folder: Path) -> list[date]:
    """The Client's inbox dates that no run has decided from, oldest first."""
    decided = dates_decided(folder)
    return [run_date for run_date in read_inbox_dates(folder) if run_date not in decided]


def _client_name(folder: Path) -> str:
    """The Client's name for its rules file's heading: its identity's, or its folder's while its
    identity file cannot be read."""
    try:
        return read_identity(folder).name
    except ClientFolderError:
        return folder.name


# --- Saving inbox dates --------------------------------------------------------------------


def save_inbox_date(
    client_folder: Path, run_date: date, files: Mapping[InboxFile, str | None]
) -> None:
    """Change the files of the Client's inbox for ``run_date``, adding the date if it has none:
    each file given text is replaced by it whole, word for word; each given None is removed; the
    rest are kept. The date is checked as a run of it reads it: the business list with the
    column mapping of the Client's rules, the replies, and any Fact changes given against the
    Fact sheet. A date left with none of its files is removed, so it is no longer an inbox date.

    Raises ClientFolderError, writing nothing, with the path and cause a run would stop with.
    Refused, with the reason, when a run has decided from the date ("Already run: Start over
    first"), when a new date is given no file, and while a run of the Client is going.
    """
    folder = require_client_folder(client_folder)
    changes = {inbox_file_path(run_date, file): text for file, text in files.items()}

    def check(candidate: Path) -> None:
        if run_date in dates_decided(folder):
            raise RefusedError("Already run: Start over first")
        if run_date not in read_inbox_dates(folder) and all(
            text is None for text in files.values()
        ):
            raise RefusedError(
                f"Give {run_date.isoformat()} at least one of a business list, Fact changes "
                "and replies"
            )
        check_inbox_date(
            candidate, run_date, fact_changes=files.get(InboxFile.FACT_CHANGES) is not None
        )

    change_checked(folder, changes, check)


def add_inbox_days(client_folder: Path, files: Sequence[NewInboxFile]) -> None:
    """Add new inbox dates to the Client, each with the files given for it, written word for
    word; all of them or, when any is refused, none. Each date is checked as a run of it reads
    it: its business list with the column mapping of the Client's rules, its replies, and its
    Fact changes against the Fact sheet.

    Raises ClientFolderError, writing nothing, with the path and cause a run would stop with.
    Refused, with the reason, writing nothing, when no file is given, a file has no date, a date
    is one the Client already has (its files change in its own row), or a date has two files of
    one kind; and while a run of the Client is going.
    """
    folder = require_client_folder(client_folder)
    if not files:
        raise RefusedError("There is nothing to save")
    if any(given.run_date is None for given in files):
        raise RefusedError("Give each file the date it arrives on")
    if problems := unwritable_inbox_files(files):
        raise RefusedError(next(iter(problems.values())))
    dates = sorted({given.run_date for given in files if given.run_date is not None})
    changes = {
        inbox_file_path(given.run_date, given.file): given.text
        for given in files
        if given.run_date is not None
    }

    def check(candidate: Path) -> None:
        for run_date in dates:
            if run_date in read_inbox_dates(folder):
                raise RefusedError(already_an_inbox_date(run_date))
        for run_date in dates:
            check_inbox_date(
                candidate,
                run_date,
                fact_changes=any(
                    given.file is InboxFile.FACT_CHANGES and given.run_date == run_date
                    for given in files
                ),
            )

    change_checked(folder, changes, check)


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
#   operator  one of: {operators}
#   value     a list for {lists} (ranges like "1000-1999",
#             both ends included); one value for {ones}; none for {nones}.
#             Text is compared ignoring case and surrounding space.
#   reason    the one-line reason for a skip; {{value}} becomes the Prospect's value for the field
#   withdraws_queued_draft
#             optional, true unless written. When a later list has a row for a Business with
#             a Draft waiting, and the row fails this rule, that Draft is withdrawn. Write
#             false for a rule about the contact rather than the Business itself, so another
#             contact at the same Business failing it withdraws nothing.""".format(
    operators=", ".join(f'"{operator}"' for operator in OPERATORS),
    lists=operators_taking(ValueKind.LIST),
    ones=operators_taking(ValueKind.ONE),
    nones=operators_taking(ValueKind.NONE),
)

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
