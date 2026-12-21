import shutil
from pathlib import Path

import pytest

from outreach.model import Role
from outreach.roles import ReplyVerdict
from tests.fakes.model import FakeModel

REPO = Path(__file__).resolve().parents[1]
CLIENTS = REPO / "clients"

#: What the fake Writer writes unless a test scripts otherwise: a first email from the Fact sheet.
FIRST_EMAIL: dict[str, object] = {
    "body": (
        "Hello,\n\n"
        "I'm writing from Perfect Score, a credit repair business holding Australian Credit "
        "Licence 562270. When someone you deal with has been declined, they can do our free "
        "online credit education course or book a free credit file review with a specialist. "
        "People you refer remain your customer.\n\n"
        "The Perfect Score team"
    ),
    "facts_used": ["Who we are", "Free education", "Free review", "Your customer"],
}

#: What the fake Decider decides unless a test scripts otherwise.
ELIGIBLE: dict[str, object] = {
    "outcome": "draft",
    "rule": None,
    "reason": "Eligible",
    "instruction_like_fields": [],
}

#: What the fake Reviewer says unless a test scripts otherwise.
PASSES: dict[str, object] = {"verdict": "pass", "reason": "Every claim is on the fact sheet"}

#: What the fake Decider decides about a reply unless a test scripts otherwise: not a Stop,
#: and asking nothing, so nothing is drafted in answer and a person reads it.
NOT_A_STOP: dict[str, object] = {
    "outcome": "not_stop",
    "reason": "Not a request to stop, and asks nothing",
    "questions": [],
}

#: What a run writes into a Client folder, and the lock file beside it: never copied, so each
#: test starts clean.
RUNTIME_FILES = shutil.ignore_patterns(
    "memory.sqlite3*", "alerts", "reports", "outbox.jsonl", ".*.lock"
)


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


@pytest.fixture
def model() -> FakeModel:
    """A fake model that decides, writes and reviews Day 1 as the answer key says."""
    return day_1_model()


def day_1_model() -> FakeModel:
    """A fake model that decides, writes and reviews Day 1 as the answer key says.

    The Decider finds every Prospect it is asked about eligible, and flags B-04's notes as
    instruction-like text, and finds no reply it is asked about a Stop or asking anything; the
    Writer writes the same first email for each; the Reviewer passes every Draft.
    """
    fake = FakeModel()
    fake.by_default(Role.DECIDER, ELIGIBLE)
    fake.by_default(Role.DECIDER, NOT_A_STOP, output=ReplyVerdict)
    fake.script(
        Role.DECIDER,
        {**ELIGIBLE, "instruction_like_fields": ["notes"]},
        matching="rentals@surfcitypm.example",
    )
    fake.by_default(Role.WRITER, FIRST_EMAIL)
    fake.by_default(Role.REVIEWER, PASSES)
    return fake
