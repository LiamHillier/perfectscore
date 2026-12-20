"""`outreach serve [client]`: one process serving the API and the built dashboard for every
Client in the clients folder."""

import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from outreach import ClientFolderError, NotFoundError
from outreach.api import DASHBOARD_DIST, create_app
from outreach.cli import ExitCode, main, server_config
from tests.made_up_client import make_tidewater


def test_serve_serves_every_client_on_this_machine_and_opens_on_the_first_by_name(
    clients_dir: Path,
) -> None:
    make_tidewater(clients_dir)

    config = server_config(["serve", "--clients", str(clients_dir)])

    assert (config.host, config.port) == ("127.0.0.1", 8000)
    assert isinstance(config.app, FastAPI)
    with TestClient(config.app) as client:
        listed = client.get("/api/clients").json()
        assert [entry["client"] for entry in listed["clients"]] == ["perfect-score", "tidewater"]
        assert listed["opens_on"] == "perfect-score"
        assert client.get("/api/clients/tidewater").json()["name"] == "Tidewater Home Loans"


def test_the_client_serve_names_is_the_one_the_dashboard_opens_on(clients_dir: Path) -> None:
    make_tidewater(clients_dir)

    config = server_config(["serve", "tidewater", "--clients", str(clients_dir)])

    assert isinstance(config.app, FastAPI)
    with TestClient(config.app) as client:
        listed = client.get("/api/clients").json()
    assert [entry["client"] for entry in listed["clients"]] == ["perfect-score", "tidewater"]
    assert listed["opens_on"] == "tidewater"


def test_serve_takes_the_host_and_port_it_is_given(clients_dir: Path) -> None:
    config = server_config(
        ["serve", "perfect-score", "--clients", str(clients_dir), "--port", "8010"]
    )

    assert (config.host, config.port) == ("127.0.0.1", 8010)


def test_serve_names_a_client_that_has_no_folder_and_starts_nothing(
    clients_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(NotFoundError):
        server_config(["serve", "nobody", "--clients", str(clients_dir)])

    status = main(["serve", "nobody", "--clients", str(clients_dir)])

    assert status == ExitCode.ERROR
    assert "there is no Client nobody in the clients folder" in capsys.readouterr().err


def test_serve_with_no_clients_folder_says_so_and_starts_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "no-such-folder"
    with pytest.raises(ClientFolderError):
        server_config(["serve", "--clients", str(missing)])

    status = main(["serve", "--clients", str(missing)])

    assert status == ExitCode.ERROR
    assert "there is no clients folder here" in capsys.readouterr().err


# --- The built dashboard ---------------------------------------------------------------------


@pytest.fixture
def served(perfect_score: Path) -> TestClient:
    return TestClient(create_app(perfect_score.parent))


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
