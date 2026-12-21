"""The identity file, ``identity.toml``: how the Client appears in every email.

Read as a run reads it, it is an ``Identity``, every line checked. As a person edits it (on Setup,
in New Client's review, and as the Brief reader proposes it) it is a ``SetupIdentity``, which holds
what was typed, even a blank, so it can be shown and fixed. The file is written from a
``SetupIdentity`` with the comments that explain each line, and read back to check it.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from outreach.own_files import IDENTITY_FILE
from outreach.toml_files import read_toml, toml_string

type _Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Identity(BaseModel):
    """How the Client appears in every email, from its identity file, every line checked as a
    run reads it."""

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
class SetupIdentity:
    """The identity file's lines as a person edits them, checked only when saved. A blank
    tagline is none."""

    name: Annotated[str, Field(description="The Client's name, as every email must give it.")]
    sender_name: Annotated[str, Field(description="Who the emails are from.")]
    sign_off: Annotated[str, Field(description="How every email is signed off.")]
    unsubscribe_line: Annotated[
        str, Field(description="The sentence code adds to the end of every email.")
    ]
    first_email_subject: Annotated[str, Field(description="The subject of every first email.")]
    tagline: Annotated[
        str | None, Field(description="A short line shown under the name, or null.")
    ] = None

    @classmethod
    def of(cls, identity: Identity) -> SetupIdentity:
        """An identity as a run read it, as a person edits it."""
        return cls(**identity.model_dump())


def read_identity(folder: Path) -> Identity:
    """The Client's identity file, as a run reads it. Raises ClientFolderError naming the file
    and the cause: it cannot be read as text, is not TOML, or a line is missing, blank or not
    one of its lines."""
    return read_toml(Identity, folder / IDENTITY_FILE)


def identity_file_text(identity: SetupIdentity) -> str:
    """The text of an identity file holding ``identity``, each line without the space around it,
    with the comments that explain each. Nothing is checked here: read it with
    :func:`read_identity` to check it."""
    name = identity.name.strip()
    blocks = [
        f"# How {name} appears. Code uses each line exactly as written here.",
        f"# The Client's name as it must appear in every email.\nname = {toml_string(name)}",
        "# Who the email is from, and how it is signed.\n"
        f"sender_name = {toml_string(identity.sender_name.strip())}\n"
        f"sign_off = {toml_string(identity.sign_off.strip())}",
        "# Added by code to the end of every Draft, word for word.\n"
        f"unsubscribe_line = {toml_string(identity.unsubscribe_line.strip())}",
        """# The subject of every first email. Replies use "Re: " and the Thread's subject.\n"""
        f"first_email_subject = {toml_string(identity.first_email_subject.strip())}",
    ]
    tagline = (identity.tagline or "").strip()
    if tagline:
        blocks.append(
            "# A short line shown under the Client's name on the dashboard.\n"
            f"tagline = {toml_string(tagline)}"
        )
    return "\n\n".join(blocks) + "\n"
