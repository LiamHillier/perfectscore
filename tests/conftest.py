import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CLIENTS = REPO / "clients"

#: What a run writes into a Client folder: never copied, so each test starts clean.
RUNTIME_FILES = shutil.ignore_patterns("memory.sqlite3*", "alerts", "outbox.jsonl")


@pytest.fixture
def clients_dir(tmp_path: Path) -> Path:
    """A temporary copy of every Client folder in the repository."""
    copy = tmp_path / "clients"
    shutil.copytree(CLIENTS, copy, ignore=RUNTIME_FILES)
    return copy


@pytest.fixture
def perfect_score(clients_dir: Path) -> Path:
    """A temporary copy of the Perfect Score Client folder."""
    return clients_dir / "perfect-score"
