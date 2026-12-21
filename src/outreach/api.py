"""The dashboard's API, and the built dashboard: a thin adapter over the core.

One process serves every Client in a clients folder: ``create_app`` takes the folder. Every
endpoint but the list of Clients names its Client, which is found in the folder each time, so a
Client added while the server runs is served at once. Each calls the core's public interface and
returns what it returns; nothing here decides anything. Approval, editing and drafting from a
Hand-off read the clock and pass the time to the core; drafting, and a run the simulation
starts, ask the real model, set up from the environment file, read each time they ask. Running
the last date again without the Fact sheet asks no model, so it needs no model settings. A run's
date is always the Client's next inbox date, never the clock. No endpoint reads or changes a
setting. A Client's rules, identity, Skill and data files (the Fact sheet, the do-not-contact
list and the inbox dates' files) are changed only through the core, which checks each change as
a run would read it; and a new Client is made only through the core, which checks every part the
same way. Reviewing a Brief, and placing later days, is code and writes nothing; the Brief
reader's proposal asks the real model, set up from the environment file's Brief reader
settings, and writes nothing. A run, Start over, a save and Create each hold the Client in the
core while they last, so each is refused (409) while another is going, whether it was asked for
here or by ``outreach run`` on the command line.

``/mcp`` is the MCP server (``outreach.mcp_server``) for the same clients folder, over MCP's
Streamable HTTP transport, so an agent elsewhere reaches the same Clients through its two tools.
It answers requests made to this machine, or to the public host names the app is given.

Everything else is the dashboard's built files (``dashboard/dist``), with any other path
answered by its ``index.html``, so a deep link opens the right screen.
"""

import json
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from outreach import (
    ENV_FILE,
    FORMATS,
    PROJECT_ROOT,
    ApproveAllResult,
    ClientFolderError,
    ClientNameError,
    ClientPart,
    DataFiles,
    Draft,
    Formats,
    GuidanceDraft,
    HandOff,
    HandOffOpener,
    InboxFile,
    ListedClient,
    Model,
    ModelError,
    NewClient,
    NewClientProblem,
    NewClientRefusedError,
    NewClientReview,
    NewInboxFile,
    NotFoundError,
    OutboxEntry,
    PlacedDays,
    RefusedError,
    Role,
    RoleUsage,
    Run,
    RunDecision,
    RunResult,
    Settings,
    SettingsError,
    Setup,
    SetupIdentity,
    SetupRules,
    Simulation,
    Skill,
    Thread,
    ThreadSummary,
    add_inbox_days,
    approve,
    approve_all,
    check_new_client,
    create_client,
    draft_from_handoff,
    edit_draft,
    find_client,
    list_clients,
    list_outbox,
    list_run_decisions,
    list_runs,
    list_threads,
    now,
    opens_on,
    place_days,
    propose_setup,
    read_data_files,
    read_identity,
    read_settings,
    read_setup,
    read_simulation,
    read_thread,
    reject,
    resolve_handoff,
    review_brief,
    run_again_without_fact_sheet,
    run_next_date,
    save_file_text,
    save_identity,
    save_inbox_date,
    save_rules,
    save_skill,
    shown_path,
    start_over,
    usage_outside_runs,
)
from outreach.mcp_server import create_server, over_http

#: The dashboard: its built files are committed with the code, and so is the OpenAPI document
#: its TypeScript types are generated from.
DASHBOARD = PROJECT_ROOT / "dashboard"
DASHBOARD_DIST = DASHBOARD / "dist"
OPENAPI_FILE = DASHBOARD / "openapi.json"

#: Nothing the dashboard loads may come from another site.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "font-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; "
    "base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)

#: Reads the time now, with its offset from UTC.
type Clock = Callable[[], datetime]


def get_clock() -> Clock:
    """The real clock. Tests override this dependency to stop it."""
    return now


def get_settings(request: Request) -> Settings:
    """The environment file the app was created with, read once for the request."""
    env_file: Path = request.app.state.env_file
    return read_settings(env_file)


def get_model(settings: Annotated[Settings, Depends(get_settings)]) -> Model:
    """The real model, set up from the environment file. Tests override this dependency with a
    fake. Raises SettingsError when the file is missing or incomplete."""
    return settings.real_model()


def get_brief_reader(settings: Annotated[Settings, Depends(get_settings)]) -> Model:
    """The real model for the Brief reader alone, set up from the environment file: a run's
    settings are not needed, nor are the Brief reader's for a run. Tests override this
    dependency with a fake. Raises SettingsError when its settings are missing or invalid."""
    return settings.real_model((Role.BRIEF_READER,))


def get_handoff_opener(
    settings: Annotated[Settings, Depends(get_settings)],
) -> HandOffOpener | None:
    """How a run opens its Hand-offs, as the environment file says, exactly as for a run from the
    command line: through the MCP server, or directly. Tests override this dependency. Raises
    SettingsError when the file's setting is neither true nor false."""
    return settings.handoff_opener()


class Problem(BaseModel):
    """Why a request was refused or found nothing, in one line."""

    detail: str


class FileProblem(BaseModel):
    """A Client file a run would stop on, so it was not changed: the file, named from inside the
    Client's folder, and the cause a run's alert gives, and the two in one line."""

    detail: str
    #: The file from inside the Client's folder, such as ``inbox/2027-02-08/prospects.csv``; a
    #: file outside it, such as the clients folder itself, as alerts show it.
    path: str
    cause: str


class ClientList(BaseModel):
    """Every Client in the clients folder, by folder name, and the one the dashboard opens on."""

    clients: list[ListedClient]
    #: The Client ``serve`` named, while the folder holds it; otherwise the first by name. None
    #: when the folder holds no Client.
    opens_on: str | None


class ClientName(BaseModel):
    """The Client's name as it must appear, and the short line shown under it, if any."""

    name: str
    tagline: str | None


class RunLog(BaseModel):
    """Every run of the Client, oldest first, and what drafting outside the runs cost."""

    runs: list[Run]
    #: The calls, tokens and cost of every Draft written from Guidance outside a run, for each
    #: role and the model that answered, in role order.
    outside_runs: list[RoleUsage]


class DraftEdit(BaseModel):
    """A person's new body for a waiting Draft: the email without its subject or unsubscribe
    line, which code keeps."""

    body: str


class HandOffGuidance(BaseModel):
    """What a person types on an open Hand-off to tell the Writer what to say: their own answer,
    used for one Draft only. It never becomes a Fact."""

    guidance: str


class HandOffNote(BaseModel):
    """What a person writes to close a Hand-off without an email: what they did about it."""

    note: str


class FileText(BaseModel):
    """A file's new text for one part of the setup, word for word."""

    part: ClientPart
    text: str


class InboxDateFiles(BaseModel):
    """The files of an inbox date to change: text replaces a file whole, null removes it. A file
    not named is kept."""

    files: dict[InboxFile, str | None]


class NewInboxFiles(BaseModel):
    """New inbox dates' files, each with the date it arrives on."""

    files: list[NewInboxFile]


class BriefText(BaseModel):
    """A Brief, or later days of a Client's data in a Brief's shape, as a person pasted it."""

    text: str


class CreateRefusal(BaseModel):
    """Why a new Client was not made: every part that fails, each with the cause a run would
    stop with. Nothing was written."""

    detail: str
    problems: list[NewClientProblem]


def create_app(
    clients_dir: Path,
    dashboard: Path = DASHBOARD_DIST,
    env_file: Path = ENV_FILE,
    *,
    opens_on: str | None = None,
    public_hosts: Sequence[str] = (),
) -> FastAPI:
    """The API for every Client in ``clients_dir``, the MCP server for them at ``/mcp``, and the
    dashboard built into ``dashboard``, which opens on the Client ``opens_on`` names, or else the
    first by name. Drafting from a Hand-off asks the real model, set up from ``env_file`` each
    time it is asked. The MCP server answers requests made to this machine, or to one of
    ``public_hosts``, the names the app is reached at from elsewhere; it serves while the app's
    lifespan runs, as uvicorn runs it."""
    mcp = create_server(clients_dir)
    mcp_routes = over_http(mcp, public_hosts).routes

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with mcp.session_manager.run():
            yield

    app = FastAPI(
        title="Partner outreach",
        summary="The dashboard's API. Nothing is sent from here.",
        version="0.1.0",
        generate_unique_id_function=_operation_id,
        lifespan=lifespan,
    )
    app.state.clients_dir = clients_dir
    app.state.opens_on = opens_on
    app.state.env_file = env_file
    app.include_router(_api)
    app.router.routes.extend(mcp_routes)
    _handle_core_errors(app)
    _serve_dashboard(app, dashboard)
    return app


def openapi_document() -> str:
    """The API's OpenAPI document, as ``dashboard/openapi.json`` holds it. It is the same for
    every Client."""
    document = create_app(Path("clients")).openapi()
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def client_folder(client: str, request: Request) -> Path:
    """The named Client's folder in the clients folder. A Client it does not hold is not found;
    a name that would leave it, such as a path or ``..``, is refused."""
    return find_client(request.app.state.clients_dir, client)


ClientFolder = Annotated[Path, Depends(client_folder)]
ClockDep = Annotated[Clock, Depends(get_clock)]
ModelDep = Annotated[Model, Depends(get_model)]
BriefReaderDep = Annotated[Model, Depends(get_brief_reader)]
HandOffOpenerDep = Annotated[HandOffOpener | None, Depends(get_handoff_opener)]

_NOT_FOUND: dict[int | str, dict[str, Any]] = {400: {"model": Problem}, 404: {"model": Problem}}
_REFUSED: dict[int | str, dict[str, Any]] = {**_NOT_FOUND, 409: {"model": Problem}}
_DRAFTING: dict[int | str, dict[str, Any]] = {
    **_REFUSED,
    502: {"model": Problem},
    503: {"model": Problem},
}
_RUNNING: dict[int | str, dict[str, Any]] = {**_REFUSED, 503: {"model": Problem}}
_SAVING: dict[int | str, dict[str, Any]] = {**_REFUSED, 422: {"model": FileProblem}}

_api = APIRouter(prefix="/api")


@_api.get("/clients")
def get_clients(request: Request) -> ClientList:
    """Every folder in the clients folder holding an identity file, by folder name, read fresh:
    each with the name and short line its identity file gives, or its folder's name and why the
    file fails validation. And the Client the dashboard opens on."""
    clients = list_clients(request.app.state.clients_dir)
    return ClientList(clients=clients, opens_on=opens_on(clients, request.app.state.opens_on))


@_api.post("/clients", status_code=201, responses={422: {"model": CreateRefusal}})
def create_a_client(request: Request, new: NewClient) -> ListedClient:
    """Make a new Client folder in the clients folder from its parts, as the clients folder then
    lists it. Every part is checked as a run reads its file; if any fails, or the folder name is
    taken or not a name, it is 422 with every failing part, and nothing is written."""
    return create_client(request.app.state.clients_dir, new)


@_api.post("/clients/check")
def check_a_client(request: Request, new: NewClient) -> list[NewClientProblem]:
    """Every part of a new Client that Create would refuse, each with the cause a run would stop
    with, checked exactly as Create checks it; none when Create would make it. Nothing is
    written."""
    return list(check_new_client(request.app.state.clients_dir, new))


@_api.get("/formats")
def get_formats() -> Formats:
    """What every Client's files have in common: each data file's name and header row, the
    operators a Field rule can use with what each takes, and the fields every column mapping
    names."""
    return FORMATS


@_api.post("/briefs/review")
def review_a_brief(brief: BriefText) -> NewClientReview:
    """A new Client from a Brief without the Brief reader: its data split from the Brief by code,
    word for word, with empty rules, identity and Skill; what could not be placed; and what to
    notice. No model reads it, and nothing is written."""
    return review_brief(brief.text)


@_api.post("/briefs/propose", responses={502: {"model": Problem}, 503: {"model": Problem}})
def propose_a_setup(brief: BriefText, model: BriefReaderDep) -> NewClientReview:
    """A new Client from a Brief with the Brief reader's proposal of its rules, identity and
    Skill, what reading it cost, and every part that fails as Create checks it. The data is
    never the model's: it comes from splitting the Brief. Nothing is written. A model with no
    usable answer is 502, and no Brief reader settings 503."""
    return propose_setup(model, brief.text)


@_api.get("/clients/{client}", responses=_NOT_FOUND)
def read_client(folder: ClientFolder) -> ClientName:
    """The Client's name and the short line under it, from its identity file."""
    identity = read_identity(folder)
    return ClientName(name=identity.name, tagline=identity.tagline)


@_api.get("/clients/{client}/threads", responses=_NOT_FOUND)
def get_threads(folder: ClientFolder) -> list[ThreadSummary]:
    """One row per Business with a message or a waiting Draft."""
    return list_threads(folder)


@_api.get("/clients/{client}/threads/{thread}", responses=_NOT_FOUND)
def get_thread(folder: ClientFolder, thread: str) -> Thread:
    """A Thread: its messages, its Drafts and its Business's Prospects."""
    return read_thread(folder, thread)


@_api.get("/clients/{client}/outbox", responses=_NOT_FOUND)
def get_outbox(folder: ClientFolder) -> list[OutboxEntry]:
    """Every approved email, in the order approved. Nothing is sent from it."""
    return list_outbox(folder)


@_api.get("/clients/{client}/runs", responses=_NOT_FOUND)
def get_runs(folder: ClientFolder) -> RunLog:
    """Every run, oldest first: its status, any alert, what it read, its counts by outcome and
    each role's calls, tokens and cost with the model that answered; and, on its own, what
    drafting from Guidance outside the runs cost."""
    return RunLog(runs=list_runs(folder), outside_runs=list(usage_outside_runs(folder)))


@_api.get("/clients/{client}/runs/{run_id}/decisions", responses=_NOT_FOUND)
def get_run_decisions(folder: ClientFolder, run_id: int) -> list[RunDecision]:
    """One run's decisions, in the order made: each item's outcome, rule and one-line reason,
    with the Thread its Business has now, the Prospect it was about and when a reply came."""
    return list_run_decisions(folder, run_id)


@_api.get("/clients/{client}/setup", responses=_NOT_FOUND)
def get_setup(folder: ClientFolder) -> Setup:
    """What the pipeline works from, read fresh from the Client's folder, with the rules in the
    shape the Setup forms edit. Reading changes nothing, and no secret is returned."""
    return read_setup(folder)


@_api.get("/clients/{client}/setup/files", responses=_NOT_FOUND)
def get_data_files(folder: ClientFolder) -> DataFiles:
    """The Client's Fact sheet, do-not-contact list and inbox dates, each file word for word with
    its count of rows, whether each date has been run, and the date a new one starts at."""
    return read_data_files(folder)


@_api.post("/clients/{client}/setup/text", status_code=204, responses=_SAVING)
def save_a_files_text(folder: ClientFolder, saved: FileText) -> None:
    """Replace the file of one part of the setup with the text given, word for word: the Fact
    sheet and the do-not-contact list, and any file a run would stop on, as text. A file a run
    would stop on is 422, with the path and cause the run would give, and a save while a run is
    going is 409; each changes nothing."""
    save_file_text(folder, saved.part, saved.text)


@_api.post("/clients/{client}/setup/inbox/place", responses=_NOT_FOUND)
def place_pasted_days(folder: ClientFolder, pasted: BriefText) -> PlacedDays:
    """Later days of the Client's data, pasted in a Brief's shape, placed on dates: each file
    with its date and kind, what is not saved from here, and why any file could not be saved
    where it is placed. A day the text gives no date for starts the day after the last inbox
    date. Nothing is written."""
    return place_days(folder, pasted.text)


@_api.post("/clients/{client}/setup/inbox", status_code=204, responses=_SAVING)
def add_new_inbox_dates(folder: ClientFolder, added: NewInboxFiles) -> None:
    """Add new inbox dates, each with its files; all of them or none. A file a run would stop on
    is 422, with the path and cause the run would give; a file with no date, a date the Client
    already has, a date with two files of one kind, and a save while a run is going are 409."""
    add_inbox_days(folder, added.files)


@_api.post("/clients/{client}/setup/inbox/{run_date}", status_code=204, responses=_SAVING)
def save_an_inbox_date(folder: ClientFolder, run_date: date, saved: InboxDateFiles) -> None:
    """Change an inbox date's files, adding the date if it is new; a date left with none is
    removed. A file a run would stop on is 422, with the path and cause the run would give; a
    date a run has decided from, a new date with no file, and a save while a run is going are
    409. Each changes nothing."""
    save_inbox_date(folder, run_date, saved.files)


@_api.post("/clients/{client}/setup/rules", status_code=204, responses=_SAVING)
def save_the_rules(folder: ClientFolder, rules: SetupRules) -> None:
    """Write the Client's rules file from the rules given, with its explanatory comments. One the
    run's reader refuses is 422, with the path and cause a run would stop with; a save while a
    run is going is 409. Either way nothing is written."""
    save_rules(folder, rules)


@_api.post("/clients/{client}/setup/identity", status_code=204, responses=_SAVING)
def save_the_identity(folder: ClientFolder, identity: SetupIdentity) -> None:
    """Write the Client's identity file from the lines given, with its explanatory comments. A
    blank required line is 422, with the path and cause a run would stop with; a save while a
    run is going is 409. Either way nothing is written."""
    save_identity(folder, identity)


@_api.post("/clients/{client}/setup/skill", status_code=204, responses=_SAVING)
def save_the_skill(folder: ClientFolder, skill: Skill) -> None:
    """Write the Client's Skill file from the name, description and body given. One the run's
    reader refuses is 422, with the path and cause a run would stop with; a save while a run is
    going is 409. Either way nothing is written."""
    save_skill(folder, skill)


@_api.post("/clients/{client}/drafts/approve-all", responses=_NOT_FOUND)
def approve_all_drafts(folder: ClientFolder, clock: ClockDep) -> ApproveAllResult:
    """Approve every waiting Draft at the time on the clock. A refused one stays waiting."""
    return approve_all(folder, clock())


@_api.post("/clients/{client}/drafts/{draft_id}/approve", responses=_REFUSED)
def approve_draft(folder: ClientFolder, draft_id: int, clock: ClockDep) -> OutboxEntry:
    """Approve a waiting Draft at the time on the clock: it is written to the Outbox file."""
    return approve(folder, draft_id, clock())


@_api.post("/clients/{client}/drafts/{draft_id}/edit", responses=_REFUSED)
def edit_draft_text(folder: ClientFolder, draft_id: int, edit: DraftEdit, clock: ClockDep) -> Draft:
    """Replace a waiting Draft's body at the time on the clock, if the edit passes every code
    check. Code keeps the subject and appends the unsubscribe line; the Writer's text is kept."""
    return edit_draft(folder, draft_id, edit.body, clock())


@_api.post("/clients/{client}/drafts/{draft_id}/reject", status_code=204, responses=_REFUSED)
def reject_draft(folder: ClientFolder, draft_id: int) -> None:
    """Reject a waiting Draft. Nothing is written to the Outbox."""
    reject(folder, draft_id)


@_api.post("/clients/{client}/handoffs/{handoff_id}/draft", responses=_DRAFTING)
def draft_from_guidance(
    folder: ClientFolder,
    handoff_id: int,
    given: HandOffGuidance,
    clock: ClockDep,
    model: ModelDep,
) -> GuidanceDraft:
    """Answer an open Hand-off with Guidance at the time on the clock: the Writer drafts an email
    from it, which goes through the same checks as any Draft. One that passes waits in the
    Approval queue, replacing any Draft waiting on the Thread; one that fails is returned
    failed, and the Hand-off stays open. A refusal is 409; a model with no usable answer is 502,
    and no model settings 503, each changing nothing."""
    return draft_from_handoff(folder, handoff_id, given.guidance, clock(), model)


@_api.post("/clients/{client}/handoffs/{handoff_id}/resolve", responses=_REFUSED)
def resolve(folder: ClientFolder, handoff_id: int, closed: HandOffNote) -> HandOff:
    """Close an open Hand-off with a person's note. No email is drafted. A Hand-off that is not
    open, or a note with nothing in it, is refused with its reason."""
    return resolve_handoff(folder, handoff_id, closed.note)


# --- Simulating the days ---------------------------------------------------------------------


@_api.get("/clients/{client}/simulation", responses=_NOT_FOUND)
def get_simulation(folder: ClientFolder) -> Simulation:
    """The Client's inbox dates, oldest first; the next to run, the earliest with no completed
    run (none once every one has been); and the date of any run going."""
    return read_simulation(folder)


@_api.post("/clients/{client}/simulation/run-next", responses=_RUNNING)
def simulate_next_date(
    folder: ClientFolder, model: ModelDep, opener: HandOffOpenerDep
) -> RunResult:
    """Run the Client's next inbox date with the real model, as the command line runs a date,
    and return what it decided once it ends. Refused (409) once every date has been run or while
    a run or starting over is going; no model settings is 503. Each changes nothing."""
    return run_next_date(folder, model, opener)


@_api.post("/clients/{client}/simulation/run-again-without-fact-sheet", responses=_REFUSED)
def simulate_without_fact_sheet(folder: ClientFolder) -> RunResult:
    """Run the Client's last inbox date again with its Fact sheet file moved aside for that run
    only: it stops with its alert before asking any model, and the file is put back. Refused
    (409) until every date has been run or while a run or starting over is going."""
    return run_again_without_fact_sheet(folder)


@_api.post("/clients/{client}/simulation/start-over", status_code=204, responses=_REFUSED)
def simulate_start_over(folder: ClientFolder) -> None:
    """Clear the Client's memory, its Outbox file, its alerts and its run reports, so the
    walk-through can be shown again. The Client's own files are never changed. Refused (409) while
    a run is going."""
    start_over(folder)


def _operation_id(route: APIRoute) -> str:
    """Name each operation after its function, so the generated types read well."""
    return route.name


def _handle_core_errors(app: FastAPI) -> None:
    """The core's refusals become responses carrying their one-line reason."""

    def handler(status: int) -> Callable[[Request, Exception], Response]:
        def respond(_: Request, error: Exception) -> Response:
            detail = error.reason if isinstance(error, RefusedError) else str(error)
            return JSONResponse({"detail": detail}, status_code=status)

        return respond

    def refused_file(request: Request, error: Exception) -> Response:
        assert isinstance(error, ClientFolderError)
        # A Client's own file is named from inside its folder, as New Client names one.
        client = request.path_params.get("client")
        within = None if client is None else request.app.state.clients_dir / client
        path = shown_path(error.path, within)
        refusal = FileProblem(detail=f"{path}: {error.cause}", path=path, cause=error.cause)
        return JSONResponse(refusal.model_dump(mode="json"), status_code=422)

    def refused_client(_: Request, error: Exception) -> Response:
        assert isinstance(error, NewClientRefusedError)
        refusal = CreateRefusal(detail=str(error), problems=list(error.problems))
        return JSONResponse(refusal.model_dump(mode="json"), status_code=422)

    app.add_exception_handler(NewClientRefusedError, refused_client)
    app.add_exception_handler(ClientNameError, handler(400))
    app.add_exception_handler(NotFoundError, handler(404))
    app.add_exception_handler(RefusedError, handler(409))
    app.add_exception_handler(ClientFolderError, refused_file)
    app.add_exception_handler(ModelError, handler(502))
    app.add_exception_handler(SettingsError, handler(503))


def _serve_dashboard(app: FastAPI, dist: Path) -> None:
    """Serve the built dashboard. Call after every API route is added: routes match in order."""

    @app.middleware("http")
    async def no_other_site(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        return response

    app.mount("/assets", StaticFiles(directory=dist / "assets", check_dir=False), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def dashboard(path: str) -> Response:
        if path.partition("/")[0] in {"api", "mcp"}:
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        index = dist / "index.html"
        if not index.is_file():
            return JSONResponse(
                {"detail": "The dashboard is not built: run `npm run build` in dashboard/"},
                status_code=503,
            )
        file = (dist / path).resolve()
        if path and file.is_file() and file.is_relative_to(dist.resolve()):
            return FileResponse(file)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
