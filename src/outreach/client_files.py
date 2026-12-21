"""The one checked way a Client's own files change: from Setup, and as New Client makes a Client.

A Client's own files are what a person writes and a run reads: its identity, Skill, rules, Fact
sheet, do-not-contact list and inbox dates. Every change to them, from Setup or from Create, is
made first in a candidate folder (a temporary copy of the Client's own files, or the new Client's
folder before it is renamed into place) and read back there with the readers a run uses. Only a
change they accept reaches the Client's folder; otherwise nothing is written, and the
ClientFolderError names the Client's own file and the cause a run would stop with. Every change is
refused while a run of the Client is going. No change touches memory, the Outbox file, alerts or
reports, so a change takes effect from the next run and every run's record stays as it was.
"""

import shutil
import tempfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from outreach.client_setup import SetupPart
from outreach.csv_files import (
    InboxFile,
    NewInboxFile,
    already_an_inbox_date,
    inbox_file_path,
    read_business_list,
    read_do_not_contact_list,
    read_fact_sheet_in_force,
    read_replies,
    unwritable_inbox_files,
)
from outreach.domain import RefusedError
from outreach.identity_file import SetupIdentity, identity_file_text, read_identity
from outreach.memory import dates_decided
from outreach.own_files import (
    DO_NOT_CONTACT_FILE,
    FACT_SHEET_FILE,
    IDENTITY_FILE,
    INBOX_DIR,
    OWN_FILES,
    RULES_FILE,
    SKILL_FILE,
    ClientFolderError,
    read_inbox_dates,
    replace_file,
    require_client_folder,
)
from outreach.rules_file import Rules, SetupRules, read_rules, rules_file_text
from outreach.simulation import changing_files
from outreach.skill_file import Skill, check_skill, read_skill, skill_file_text

#: A change to a Client's own files, by path within its folder: text replaces a file whole and
#: word for word, None removes it.
type Changes = Mapping[str, str | None]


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


def check_inbox_date(folder: Path, run_date: date, *, fact_changes: bool) -> None:
    """An inbox date in ``folder`` as a run of it reads it: its business list with the rules'
    column mapping and its replies; and, with ``fact_changes``, its Fact changes applied to the
    Fact sheet."""
    read_business_list(folder, read_rules(folder).columns, run_date)
    read_replies(folder, run_date)
    if fact_changes:
        read_fact_sheet_in_force(folder, date.max)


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
