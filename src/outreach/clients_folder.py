"""The clients folder: every Client in it, and the folder of the one a person names.

A Client is a folder directly in the clients folder holding an identity file, named by the
folder's name. Both are read fresh each time, so a Client added while a server runs is found.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from outreach.domain import NotFoundError
from outreach.identity_file import read_identity
from outreach.own_files import IDENTITY_FILE, ClientFolderError
from outreach.paths import shown_path


class ClientNameError(ValueError):
    """A name that cannot be a Client's, because it is not one folder directly in the clients
    folder: a path, ``.`` or ``..``. Nothing outside the clients folder is ever read for it."""


@dataclass(frozen=True)
class ListedClient:
    """A Client in the clients folder, as the dashboard's switcher lists it."""

    #: The Client's folder name: how the command line, the API and the dashboard name it.
    client: str
    #: The name its identity file gives, or the folder's name when the file fails validation.
    name: str
    #: The short line shown under the name, if the identity file gives one.
    tagline: str | None
    #: Why the identity file fails validation, as a run would stop with; None when it passes.
    problem: str | None


def require_clients_folder(clients_dir: Path) -> Path:
    """The clients folder. Raises ClientFolderError when there is none."""
    if not clients_dir.is_dir():
        raise ClientFolderError(clients_dir, "there is no clients folder here")
    return clients_dir


def list_clients(clients_dir: Path) -> list[ListedClient]:
    """Every Client in the clients folder, by folder name. One whose identity file fails
    validation is still listed, under its folder's name, with why. A hidden folder, such as the
    one a new Client is made in, is not a Client. Raises ClientFolderError when there is no
    clients folder."""
    require_clients_folder(clients_dir)
    return [
        _listed(folder)
        for folder in sorted(clients_dir.iterdir(), key=lambda folder: folder.name)
        if (folder / IDENTITY_FILE).is_file() and not folder.name.startswith(".")
    ]


def opens_on(clients: Sequence[ListedClient], named: str | None) -> str | None:
    """The Client the dashboard opens on, by folder name: the one ``named``, while ``clients``
    holds it; otherwise the first by name. None when there is no Client."""
    names = [listed.client for listed in clients]
    return named if named in names else next(iter(names), None)


def find_client(clients_dir: Path, client: str) -> Path:
    """The named Client's folder. Raises ClientNameError for a name that would leave the clients
    folder, and NotFoundError when the clients folder holds no such Client."""
    if client in {"", ".", ".."} or any(mark in client for mark in "/\\:\0"):
        raise ClientNameError(
            f'"{client}" is not a Client\'s name: a Client is named by its folder in the clients '
            "folder"
        )
    folder = clients_dir / client
    if not (folder / IDENTITY_FILE).is_file():
        raise NotFoundError(f"there is no Client {client} in the clients folder")
    return folder


def _listed(folder: Path) -> ListedClient:
    try:
        identity = read_identity(folder)
    except ClientFolderError as error:
        problem = f"{shown_path(error.path, folder)}: {error.cause}"
        return ListedClient(client=folder.name, name=folder.name, tagline=None, problem=problem)
    return ListedClient(
        client=folder.name, name=identity.name, tagline=identity.tagline, problem=None
    )
