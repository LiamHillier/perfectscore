"""Partner outreach: the core's public interface.

The command line, the API and the MCP server import from here and nowhere else.
"""

from outreach.client import ClientFolderError
from outreach.core import RunResult, list_decisions, list_prospects, list_queue, run_day
from outreach.domain import (
    Decision,
    Draft,
    DraftStatus,
    ItemKind,
    Outcome,
    Prospect,
    RuleFailure,
    RunStatus,
)
from outreach.model import Model, ModelError
from outreach.report import render_queue, render_run_report

__all__ = [
    "ClientFolderError",
    "Decision",
    "Draft",
    "DraftStatus",
    "ItemKind",
    "Model",
    "ModelError",
    "Outcome",
    "Prospect",
    "RuleFailure",
    "RunResult",
    "RunStatus",
    "list_decisions",
    "list_prospects",
    "list_queue",
    "render_queue",
    "render_run_report",
    "run_day",
]
