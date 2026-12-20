"""Partner outreach: the core's public interface.

The command line, the API and the MCP server import from here and nowhere else.
"""

from outreach.client import ClientFolderError
from outreach.core import RunResult, list_decisions, list_prospects, run_day
from outreach.domain import Decision, ItemKind, Outcome, Prospect, RuleFailure, RunStatus
from outreach.report import render_run_report

__all__ = [
    "ClientFolderError",
    "Decision",
    "ItemKind",
    "Outcome",
    "Prospect",
    "RuleFailure",
    "RunResult",
    "RunStatus",
    "list_decisions",
    "list_prospects",
    "render_run_report",
    "run_day",
]
