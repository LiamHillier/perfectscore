"""Where the project's files are, the clock, and the environment file's settings: what the
command line, the API and the MCP server share.

The core never reads the clock: an adapter reads it here for a person's action (approving,
editing, drafting from Guidance, logging a contact) and passes the time in. The environment file
(.env; see .env.example) is read once, here, for both its settings: the real model's, and
whether a run opens its Hand-offs through the MCP server. The command line and the API each set
up the real model and a run's Hand-off opener from it here, the same way.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from dotenv import dotenv_values
from pydantic import SecretStr

from outreach.handoffs import HandOffOpener
from outreach.mcp_handoffs import McpHandOffs
from outreach.model import RUN_ROLES, AnthropicModel, Model, ModelSettings, Role, RoleSettings
from outreach.paths import CLIENTS_DIR, ENV_FILE, PROJECT_ROOT

__all__ = [
    "API_KEY_SETTING",
    "CLIENTS_DIR",
    "ENV_FILE",
    "HANDOFFS_SETTING",
    "PROJECT_ROOT",
    "Settings",
    "SettingsError",
    "now",
    "read_settings",
]

#: The environment file's name for the Anthropic API key.
API_KEY_SETTING = "ANTHROPIC_API_KEY"

#: The environment file's setting that sends a run's Hand-offs through the MCP server.
HANDOFFS_SETTING = "HANDOFFS_THROUGH_MCP_SERVER"


def now() -> datetime:
    """The time now, with this machine's offset from UTC."""
    return datetime.now().astimezone()


class SettingsError(Exception):
    """The environment file is missing, or a setting in it is missing or invalid: ``path`` is the
    file, ``cause`` why. The API key's value is never part of the cause."""

    def __init__(self, path: Path, cause: str) -> None:
        super().__init__(f"{path}: {cause}")
        self.path = path
        self.cause = cause


@dataclass(frozen=True)
class Settings:
    """The environment file, read once. Each setting is checked when it is asked for, so a
    command that needs no model runs without the model settings."""

    path: Path
    #: Each setting's value, stripped; None when there is no file.
    values: Mapping[str, str] | None

    def model(self, roles: Sequence[Role] = RUN_ROLES) -> ModelSettings:
        """The real model's settings for ``roles``, by default the roles a run asks: the API key
        and, for each role, its model and its prices. There are no defaults. Raises SettingsError
        naming every setting with no value, or the first that is invalid."""
        if self.values is None:
            raise SettingsError(
                self.path, "file is missing; copy .env.example to .env and fill it in"
            )
        names = [API_KEY_SETTING, *(name for role in roles for name in _role_setting_names(role))]
        missing = [name for name in names if not self.values.get(name)]
        if missing:
            raise SettingsError(self.path, f"no value for {', '.join(missing)}")
        settings = {}
        for role in roles:
            model, input_price, output_price = _role_setting_names(role)
            settings[role] = RoleSettings(
                model=self.values[model],
                input_usd_per_mtok=self._price(input_price),
                output_usd_per_mtok=self._price(output_price),
            )
        return ModelSettings(api_key=SecretStr(self.values[API_KEY_SETTING]), roles=settings)

    def real_model(self, roles: Sequence[Role] = RUN_ROLES) -> Model:
        """The real model, set up for ``roles`` (by default the roles a run asks) from the
        model's settings. Raises SettingsError as ``model`` does."""
        return AnthropicModel(self.model(roles))

    def handoff_opener(self) -> HandOffOpener | None:
        """How a run opens its Hand-offs: through the MCP server when HANDOFFS_THROUGH_MCP_SERVER
        is true; otherwise None, so the run opens them itself, directly through the core. No file,
        or no value, means directly. Raises SettingsError when the value is neither true nor
        false."""
        value = (self.values or {}).get(HANDOFFS_SETTING, "")
        match value.lower():
            case "" | "false":
                return None
            case "true":
                return McpHandOffs()
        raise SettingsError(self.path, f"{HANDOFFS_SETTING} must be true or false, not {value!r}")

    def _price(self, name: str) -> float:
        try:
            price = float((self.values or {})[name])
        except ValueError:
            price = math.nan
        if not math.isfinite(price) or price < 0:
            raise SettingsError(
                self.path, f"{name} is not a price in US dollars per million tokens"
            )
        return price


def read_settings(env_file: Path = ENV_FILE) -> Settings:
    """Read the environment file. A missing file is not an error here: asking it for the model's
    settings is."""
    if not env_file.is_file():
        return Settings(env_file, None)
    values = dotenv_values(env_file, interpolate=False, encoding="utf-8")
    return Settings(env_file, {name: (value or "").strip() for name, value in values.items()})


def _role_setting_names(role: Role) -> tuple[str, str, str]:
    """The environment file's names for a role's model and its prices in and out."""
    prefix = role.upper()
    return f"{prefix}_MODEL", f"{prefix}_INPUT_USD_PER_MTOK", f"{prefix}_OUTPUT_USD_PER_MTOK"
