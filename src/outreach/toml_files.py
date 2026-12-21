"""The TOML a Client's rules file and identity file are written in: a file's text read into a
checked model, and each value written back exactly."""

import re
import tomllib
from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, ValidationError

from outreach.own_files import ClientFolderError, read_text

#: A line holding a list longer than this is written one item to a line.
_LINE_LENGTH = 100
#: A key TOML takes without quotes.
_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")
#: What a TOML literal string cannot hold, and a basic string holds only escaped.
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def read_toml[M: BaseModel](model: type[M], path: Path) -> M:
    """The TOML file at ``path``, checked by ``model``. Raises ClientFolderError naming the file
    when it cannot be read as text (see ``read_text``), is not TOML, or ``model`` refuses it,
    with each problem the model finds."""
    try:
        data = tomllib.loads(read_text(path))
    except tomllib.TOMLDecodeError as error:
        raise ClientFolderError(path, f"not valid TOML: {error}") from None
    try:
        return model.model_validate(data)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in problem['loc'])}: {problem['msg']}"
            for problem in error.errors()
        )
        raise ClientFolderError(path, problems) from None


def toml_key(name: str) -> str:
    """A TOML key naming ``name``: bare when TOML takes it bare, otherwise quoted."""
    return name if _BARE_KEY.fullmatch(name) else toml_string(name)


def toml_string(text: str) -> str:
    """A TOML string holding ``text`` exactly: in single quotes when it holds a double quote and
    can be written without escapes, otherwise in double quotes with every escape it needs."""
    if '"' in text and "'" not in text and not _CONTROL.search(text):
        return f"'{text}'"
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + _CONTROL.sub(_escape, escaped) + '"'


def toml_list(key: str, items: Sequence[str]) -> str:
    """``key = [...]`` on one line when it fits, otherwise one item to a line."""
    strings = [toml_string(item) for item in items]
    one_line = f"{key} = [{', '.join(strings)}]"
    if len(one_line) <= _LINE_LENGTH:
        return one_line
    return "\n".join([f"{key} = [", *(f"    {string}," for string in strings), "]"])


def _escape(match: re.Match[str]) -> str:
    character = match[0]
    named = {"\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r"}
    return named.get(character, f"\\u{ord(character):04x}")
