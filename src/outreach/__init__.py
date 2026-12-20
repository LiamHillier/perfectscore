"""Partner outreach: the core's public interface.

The command line, the API and the MCP server import from here and nowhere else.
"""

from outreach.client import ClientFolderError
from outreach.core import (
    RefusedError,
    RunResult,
    list_decisions,
    list_handoffs,
    list_prospects,
    list_queue,
    list_runs,
    resolve_handoff,
    run_day,
)
from outreach.domain import (
    Alert,
    CheckResult,
    Decision,
    Draft,
    DraftStatus,
    HandOff,
    HandOffCause,
    HandOffStatus,
    ItemKind,
    Outcome,
    Prospect,
    RuleFailure,
    Run,
    RunStatus,
)
from outreach.model import Model, ModelError, NoModel
from outreach.report import render_handoffs, render_queue, render_run_report

__all__ = [
    "Alert",
    "CheckResult",
    "ClientFolderError",
    "Decision",
    "Draft",
    "DraftStatus",
    "HandOff",
    "HandOffCause",
    "HandOffStatus",
    "ItemKind",
    "Model",
    "ModelError",
    "NoModel",
    "Outcome",
    "Prospect",
    "RefusedError",
    "RuleFailure",
    "Run",
    "RunResult",
    "RunStatus",
    "list_decisions",
    "list_handoffs",
    "list_prospects",
    "list_queue",
    "list_runs",
    "render_handoffs",
    "render_queue",
    "render_run_report",
    "resolve_handoff",
    "run_day",
]
