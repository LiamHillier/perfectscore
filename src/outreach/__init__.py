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
    RuleFailure,
    Run,
    RunStatus,
)
from outreach.model import Model, ModelError, NoModel
from outreach.report import render_queue, render_run_report

__all__ = [
    "Alert",
    "ClientFolderError",
    "Decision",
    "Draft",
    "DraftStatus",
    "ItemKind",
    "Model",
    "ModelError",
    "NoModel",
    "Outcome",
    "Prospect",
    "RuleFailure",
    "Run",
    "RunResult",
    "RunStatus",
    "list_decisions",
    "list_prospects",
    "list_queue",
    "list_runs",
    "render_queue",
    "render_run_report",
    "run_day",
]
