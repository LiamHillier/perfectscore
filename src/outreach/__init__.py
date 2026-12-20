"""Partner outreach: the core's public interface.

The command line, the API and the MCP server import from here and nowhere else.
"""

from outreach.client import ClientFolderError
from outreach.core import (
    RunResult,
    list_decisions,
    list_prospects,
    list_queue,
    list_runs,
    run_day,
)
from outreach.domain import (
    Alert,
    Decision,
    Draft,
    DraftStatus,
    ItemKind,
    Outcome,
    Prospect,
    RoleUsage,
    RuleFailure,
    Run,
    RunStatus,
)
from outreach.model import (
    AnthropicModel,
    Model,
    ModelError,
    ModelSettingsError,
    read_model_settings,
)
from outreach.report import render_queue, render_run_report, render_runs

__all__ = [
    "Alert",
    "AnthropicModel",
    "ClientFolderError",
    "Decision",
    "Draft",
    "DraftStatus",
    "ItemKind",
    "Model",
    "ModelError",
    "ModelSettingsError",
    "Outcome",
    "Prospect",
    "RoleUsage",
    "RuleFailure",
    "Run",
    "RunResult",
    "RunStatus",
    "list_decisions",
    "list_prospects",
    "list_queue",
    "list_runs",
    "read_model_settings",
    "render_queue",
    "render_run_report",
    "render_runs",
    "run_day",
]
