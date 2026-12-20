"""`outreach serve <client>`: one process serving the API and the built dashboard."""

import re
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from outreach.api import DASHBOARD_DIST, create_app
from outreach.cli import ExitCode, main


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Each server `serve` would start, recorded instead of started."""
    servers: list[dict[str, Any]] = []

    def run(app: FastAPI, **options: Any) -> None:
        servers.append({"app": app, **options})

    monkeypatch.setattr(uvicorn, "run", run)
    return servers


def test_serve_starts_one_server_for_the_named_client_on_this_machine(
    clients_dir: Path, started: list[dict[str, Any]]
) -> None:
    status = main(["serve", "perfect-score", "--clients", str(clients_dir)])

    [server] = started
    assert status == ExitCode.COMPLETED
    assert (server["host"], server["port"]) == ("127.0.0.1", 8000)
    app: FastAPI = server["app"]
    with TestClient(app) as client:
        assert client.get("/api/served-client").json() == {"client": "perfect-score"}
        assert client.get("/api/clients/perfect-score").json()["name"] == "Perfect Score"


def test_serve_names_a_client_that_has_no_folder_and_starts_nothing(
    clients_dir: Path, started: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    status = main(["serve", "nobody", "--clients", str(clients_dir)])

    assert status == ExitCode.ERROR
    assert "nobody" in capsys.readouterr().err
    assert started == []


# --- The built dashboard ---------------------------------------------------------------------


@pytest.fixture
def served(perfect_score: Path) -> TestClient:
    return TestClient(create_app(perfect_score))


def test_the_dashboard_is_served_from_its_built_files(served: TestClient) -> None:
    page = served.get("/")

    assert page.status_code == 200
    assert '<div id="root">' in page.text
    for asset in re.findall(r'(?:src|href)="(/assets/[^"]+)"', page.text):
        assert served.get(asset).status_code == 200


def test_a_deep_link_opens_the_dashboard(served: TestClient) -> None:
    page = served.get("/threads?filter=outbox&thread=B-04")

    assert page.status_code == 200
    assert '<div id="root">' in page.text


def test_an_unknown_api_path_is_not_the_dashboard(served: TestClient) -> None:
    assert served.get("/api/nothing-here").status_code == 404
    assert served.get("/assets/nothing-here.js").status_code == 404


def test_the_browser_is_told_to_load_nothing_from_another_site(served: TestClient) -> None:
    policy = served.get("/").headers["content-security-policy"]

    directives = dict(part.strip().split(" ", 1) for part in policy.split(";"))
    assert directives["default-src"] == "'self'"
    for directive in ("script-src", "style-src", "font-src", "img-src", "connect-src"):
        assert "http" not in directives[directive]
        assert "'self'" in directives[directive]


def test_the_built_files_bundle_the_fonts_and_link_to_no_other_site() -> None:
    page = (DASHBOARD_DIST / "index.html").read_text(encoding="utf-8")
    styles = "".join(
        file.read_text(encoding="utf-8") for file in (DASHBOARD_DIST / "assets").glob("*.css")
    )
    fonts = [file.name for file in (DASHBOARD_DIST / "assets").iterdir()]

    assert not re.search(r'(?:src|href)="(?:https?:)?//', page)
    assert not re.search(r"url\(\s*['\"]?(?:https?:)?//", styles)
    assert not re.search(r"@import\s+(?:url\()?\s*['\"]?(?:https?:)?//", styles)
    for family in ("geist", "geist-mono", "instrument-serif"):
        assert any(name.startswith(f"{family}-latin-") for name in fonts), family
