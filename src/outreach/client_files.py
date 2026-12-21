"""The one checked way a Client's own files change, from Setup, and are made, by New Client: in a
candidate folder, checked there by the check of a Client folder (``folder_check``), and put in
place only when it passes.

A Client's own files are what a person writes and a run reads: its identity, Skill, rules, Fact
sheet, do-not-contact list and inbox dates. A candidate is a hidden folder made in the folder its
files go to, so they can be put in place by renaming: for a change, a copy of the Client's own
files with the change made; for a new Client, its whole folder.

- A new Client's candidate is renamed into place whole, so a Client is never half-made.
- A change is moved into the Client's folder a file at a time. A rename replaces one file whole on
  Windows and POSIX alike, but neither renames several files at once, so this is as near to the
  change going in whole as the file system allows: it is done holding the Client, so no run or
  other change of it starts meanwhile; every file it replaces or removes is kept until all are in
  place, and put back if any cannot be. Only a crash midway can leave part of a change, and never
  a half-written file.

A change is refused, writing nothing, when the check of its candidate finds a file a run would
stop on that the change writes, or that a file it writes is read with, or that the Client's folder
did not have before (see ``folder_check.refusal``); the ClientFolderError names the Client's own
file and the cause a run would stop with. Every change is refused while a run of the Client is
going. No change touches memory, the Outbox file, alerts or reports, so a change takes effect from
the next run and every run's record stays as it was.
"""

import shutil
import tempfile
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from outreach.csv_files import (
    InboxFile,
    NewInboxFile,
    already_an_inbox_date,
    inbox_file_path,
    unwritable_inbox_files,
)
from outreach.domain import RefusedError
from outreach.folder_check import (
    PART_FILES,
    ClientPart,
    FolderProblem,
    check_folder,
    refusal,
)
from outreach.identity_file import SetupIdentity, identity_file_text, read_identity
from outreach.memory import dates_decided
from outreach.own_files import (
    IDENTITY_FILE,
    INBOX_DIR,
    OWN_FILES,
    RULES_FILE,
    SKILL_FILE,
    ClientFolderError,
    read_inbox_dates,
    require_client_folder,
)
from outreach.rules_file import SetupRules, rules_file_text
from outreach.simulation import changing_files
from outreach.skill_file import Skill, skill_file_text, unwritable_skill

#: Files of a Client's, by path within its folder: text is a file's whole text, word for word;
#: None is no file there.
type Files = Mapping[str, str | None]


# --- The candidate ----------------------------------------------------------------------------


@contextmanager
def candidate_folder(*, copy_of: Path | None = None, inside: Path | None = None) -> Iterator[Path]:
    """A temporary folder to write a Client's files in and check them there: a copy of the
    Client's own files in ``copy_of``, or empty for a new Client. Made ``inside`` a folder,
    hidden, when given, so its files can be put in place there by renaming; elsewhere when it is
    only checked. Removed afterwards, with whatever is left in it."""
    prefix = ".candidate-" if inside else "outreach-candidate-"
    folder = Path(tempfile.mkdtemp(prefix=prefix, dir=inside))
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


def write_files(candidate: Path, files: Files) -> None:
    """Write ``files`` in a candidate: each given text written as given, each given None
    removed, with its inbox date when that leaves the date no file."""
    for name, text in files.items():
        path = candidate / name
        if text is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="")
        else:
            path.unlink(missing_ok=True)
    _remove_empty_inbox_dates(candidate, files)


def put_in_place(candidate: Path, folder: Path, files: Collection[str] | None = None) -> None:
    """Put a checked candidate's files in place. With ``files``, a change: each of them, by path
    within the Client's ``folder``, is moved there from the candidate, replacing the file there,
    or removed there when the candidate has none; all of them or none (see the module). Without,
    a new Client: the candidate is renamed whole to become ``folder``, which must not exist.

    Raises ClientFolderError naming the file that could not be put in place, having put back
    every file it had changed."""
    if files is None:
        candidate.rename(folder)
        return
    kept = candidate / ".replaced"
    moved: list[str] = []
    file = ""
    try:
        for file in files:
            if (folder / file).is_file():
                (kept / file).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(folder / file, kept / file)
        for file in files:
            own, new = folder / file, candidate / file
            if new.is_file():
                own.parent.mkdir(parents=True, exist_ok=True)
                new.replace(own)
            else:
                own.unlink(missing_ok=True)
            moved.append(file)
    except OSError as error:
        for done in reversed(moved):
            if (kept / done).is_file():
                (kept / done).replace(folder / done)
            else:
                (folder / done).unlink(missing_ok=True)
        _remove_empty_inbox_dates(folder, files)
        raise ClientFolderError(folder / file, f"cannot be replaced: {error.strerror}") from None
    _remove_empty_inbox_dates(folder, files)


def _remove_empty_inbox_dates(folder: Path, files: Collection[str]) -> None:
    """Remove each inbox date's folder of ``files`` that is left with no file, so it is no
    longer an inbox date."""
    for name in files:
        day = (folder / name).parent
        if day.parent == folder / INBOX_DIR and day.is_dir() and not any(day.iterdir()):
            day.rmdir()


def _change(
    client_folder: Path,
    files: Files,
    *,
    refuse: Callable[[Path], None] | None = None,
    given: Sequence[FolderProblem] = (),
) -> None:
    """Make the change ``files`` to the Client's own files, checked in a candidate first.
    ``refuse`` raises RefusedError for a change the Client's folder does not take, such as one to
    a date already run; ``given`` are problems found in the change as given, before it is
    written, such as a Skill that cannot be written as given. Raises as the module says."""
    folder = require_client_folder(client_folder)
    with changing_files(folder):
        if refuse is not None:
            refuse(folder)
        decided = dates_decided(folder)
        before = check_folder(folder, decided)
        with candidate_folder(copy_of=folder, inside=folder.parent) as candidate:
            write_files(candidate, files)
            problem = next(iter(given), None) or refusal(
                before, check_folder(candidate, decided), files
            )
            if problem is not None:
                raise ClientFolderError(folder / problem.file, problem.cause)
            put_in_place(candidate, folder, files)


# --- Saving from Setup ------------------------------------------------------------------------


def save_rules(client_folder: Path, rules: SetupRules) -> None:
    """Write the Client's rules file from ``rules``, with its explanatory comments.

    Raises ClientFolderError, with the path and cause a run would stop with, writing nothing,
    when the file would fail the run's reader (a Field rule's field not mapped, an operator not
    in the fixed set, a value the operator does not take, a required field not mapped), or when
    a business list on a date not yet run lacks a column the mapping names, as the run of that
    date would read it. Refused, with the reason, while a run of the Client is going.
    """
    _change(client_folder, {RULES_FILE: rules_file_text(_client_name(client_folder), rules)})


def save_identity(client_folder: Path, identity: SetupIdentity) -> None:
    """Write the Client's identity file from ``identity``, with its explanatory comments, each
    line kept as given without the space around it.

    Raises ClientFolderError, with the path and cause a run would stop with, writing nothing,
    when a required line is blank. Refused, with the reason, while a run of the Client is going.
    """
    _change(client_folder, {IDENTITY_FILE: identity_file_text(identity)})


def save_skill(client_folder: Path, skill: Skill) -> None:
    """Write the Client's Skill file from ``skill``: its name and description as frontmatter,
    then its body.

    Raises ClientFolderError, with the path and cause a run would stop with, writing nothing,
    when the Writer could not load it as given (a name that is not lower-case letters, digits
    and hyphens, a blank description or body, a name or description over two lines). Refused,
    with the reason, while a run of the Client is going.
    """
    cause = unwritable_skill(skill)
    _change(
        client_folder,
        {SKILL_FILE: skill_file_text(skill)},
        given=[FolderProblem(ClientPart.SKILL, SKILL_FILE, cause)] if cause else [],
    )


def save_file_text(client_folder: Path, part: ClientPart, text: str) -> None:
    """Replace the file of one part of the Client's setup with ``text``, word for word: how a
    file a run would stop on is fixed. It is checked as a run reads it: the rules with every
    business list on a date not yet run, the Fact sheet with every inbox date's Fact changes
    applied.

    Raises ClientFolderError, with the path and cause a run would stop with, writing nothing.
    Refused, with the reason, for a part that is not one file (an inbox date's files change in
    its row), and while a run of the Client is going.
    """
    file = PART_FILES.get(part)
    if file is None:
        raise RefusedError(f"The {part} is not one file: change its files where they are shown")
    _change(client_folder, {file: text})


def _client_name(folder: Path) -> str:
    """The Client's name for its rules file's heading: its identity's, or its folder's while its
    identity file cannot be read."""
    try:
        return read_identity(folder).name
    except ClientFolderError:
        return folder.name


# --- Saving inbox dates -----------------------------------------------------------------------


def save_inbox_date(
    client_folder: Path, run_date: date, files: Mapping[InboxFile, str | None]
) -> None:
    """Change the files of the Client's inbox for ``run_date``, adding the date if it has none:
    each file given text is replaced by it whole, word for word; each given None is removed; the
    rest are kept. The date is checked as a run of it reads it: the business list with the
    column mapping of the Client's rules, the replies, and any Fact changes against the Fact
    sheet. A date left with none of its files is removed, so it is no longer an inbox date.

    Raises ClientFolderError, writing nothing, with the path and cause a run would stop with.
    Refused, with the reason, when a run has decided from the date ("Already run: Start over
    first"), when a new date is given no file, and while a run of the Client is going.
    """

    def refuse(folder: Path) -> None:
        if run_date in dates_decided(folder):
            raise RefusedError("Already run: Start over first")
        if run_date not in read_inbox_dates(folder) and all(
            text is None for text in files.values()
        ):
            raise RefusedError(
                f"Give {run_date.isoformat()} at least one of a business list, Fact changes "
                "and replies"
            )

    _change(
        client_folder,
        {inbox_file_path(run_date, file): text for file, text in files.items()},
        refuse=refuse,
    )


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
    if not files:
        raise RefusedError("There is nothing to save")
    if any(given.run_date is None for given in files):
        raise RefusedError("Give each file the date it arrives on")
    if problems := unwritable_inbox_files(files):
        raise RefusedError(next(iter(problems.values())))
    dates = sorted({given.run_date for given in files if given.run_date is not None})

    def refuse(folder: Path) -> None:
        for run_date in dates:
            if run_date in read_inbox_dates(folder):
                raise RefusedError(already_an_inbox_date(run_date))

    _change(
        client_folder,
        {
            inbox_file_path(given.run_date, given.file): given.text
            for given in files
            if given.run_date is not None
        },
        refuse=refuse,
    )
