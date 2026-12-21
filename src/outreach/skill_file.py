"""The Skill file, ``SKILL.md``: the Client's business rules and tone, as a Claude Skill the Writer
writes under.

A ``Skill`` is both how the Writer loads it and how a person edits it: its name, its description
and its body. The file is written from one, its name and description as frontmatter, and read
back to check it.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from pydantic import Field

from outreach.own_files import SKILL_FILE, ClientFolderError, read_text

#: A Skill file: frontmatter between ``---`` lines, then the body.
_SKILL_FILE = re.compile(r"---\n(.*?)\n---(?:\n(.*))?", re.DOTALL)
#: A Claude Skill's name: lower-case letters, digits and single hyphens.
_SKILL_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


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


def read_skill(folder: Path) -> Skill:
    """The Client's Skill file, as the Writer loads it. Raises ClientFolderError naming the file
    and the cause: it cannot be read as text, has no frontmatter, or its name, description or
    body is missing or not one the Writer can load."""
    path = folder / SKILL_FILE
    match = _SKILL_FILE.fullmatch(read_text(path).replace("\r\n", "\n"))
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


def skill_file_text(skill: Skill) -> str:
    """The text of a Skill file: its name and description as frontmatter, then its body, each
    without the space around it. Nothing is checked here: read it with :func:`read_skill`, then
    :func:`check_skill`, to check it."""
    return (
        f"---\nname: {skill.name.strip()}\ndescription: {skill.description.strip()}\n---\n\n"
        f"{skill.body.strip()}\n"
    )


def check_skill(folder: Path, given: Skill) -> None:
    """Check that the Skill file in ``folder``, written from ``given``, is ``given`` as the Writer
    loads it, the space around each part aside: a name or description over two lines would not
    be. Raises ClientFolderError naming the file when it is not, or when it cannot be read (see
    :func:`read_skill`)."""
    as_written = Skill(given.name.strip(), given.description.strip(), given.body.strip())
    if read_skill(folder) != as_written:
        raise ClientFolderError(
            folder / SKILL_FILE, "the name and the description must each be one line"
        )
