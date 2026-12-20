"""A made-up second Client, unlike Perfect Score in every file, to show nothing about Perfect
Score lives in code: Tidewater Home Loans, a Melbourne mortgage broker writing to real estate
agents and conveyancers. Its folder is tests/clients/tidewater: other column names, Field and
Judgement rules, Hand-off topics, Stop keywords, Skill and Fact sheet, no short line under its
name, a do-not-contact list with no dates, and two days of inbox.

``tidewater_model()`` is a fake model that decides, writes and reviews both days as the tests
expect.
"""

import shutil
from datetime import date
from pathlib import Path

from outreach.model import Role
from outreach.roles import ReplyVerdict
from tests.answer_key import asked, question
from tests.conftest import NOT_A_STOP, PASSES, RUNTIME_FILES
from tests.fakes.model import FakeModel

FOLDER = Path(__file__).resolve().parent / "clients" / "tidewater"
DAY_1 = date(2027, 2, 1)
DAY_2 = date(2027, 2, 2)

#: Day 2's replies, as its replies file gives them.
T101_REPLY = "Sounds useful. Does it cost my buyers anything? And what rates could you get them?"
T108_REPLY = "Would you agree to work only with our agency?"

ELIGIBLE: dict[str, object] = {
    "outcome": "draft",
    "rule": None,
    "reason": "Eligible",
    "instruction_like_fields": [],
}
COMMERCIAL_ONLY: dict[str, object] = {
    "outcome": "skip",
    "rule": 1,
    "reason": "Sells only commercial property",
    "instruction_like_fields": [],
}
FIRST_EMAIL: dict[str, object] = {
    "body": (
        "Hello,\n\nTidewater Home Loans is a mortgage broker in Melbourne. We compare home loans "
        "from many lenders, and our service costs the buyer nothing. We contact a referred buyer "
        "within one business day.\n\nTidewater lending desk"
    ),
    "facts_used": ["Who we are", "What we do", "Cost to the buyer", "Response time"],
}
COST = question(
    "Whether it costs buyers anything", "Does it cost my buyers anything?", ("Cost to the buyer",)
)
RATES = question("What rates Tidewater could get", "what rates could you get them?", topic="rates")
EXCLUSIVE = question("Whether Tidewater would work only with them", T108_REPLY, topic="exclusivity")
COST_ANSWERED: dict[str, object] = {
    "body": (
        "Hello,\n\nNo. Tidewater Home Loans costs your buyers nothing; the lender pays us. On "
        "rates, a member of our team will follow up with you.\n\nTidewater lending desk"
    ),
    "facts_used": ["Cost to the buyer"],
}


def make_tidewater(parent: Path) -> Path:
    """Copy the made-up Client's folder under ``parent`` and return the copy."""
    return Path(shutil.copytree(FOLDER, parent / "tidewater", ignore=RUNTIME_FILES))


def tidewater_model() -> FakeModel:
    """A fake model for Tidewater's two days. The Decider finds every agency it is asked about
    eligible, but skips the commercial-only one by the Judgement rule and flags the planted
    remarks; on Day 2 it reads the replies' questions. The Writer writes the same first email
    for each and answers the question on cost; the Reviewer passes every Draft."""
    fake = FakeModel()
    fake.by_default(Role.DECIDER, ELIGIBLE)
    fake.by_default(Role.DECIDER, NOT_A_STOP, output=ReplyVerdict)
    fake.script(Role.DECIDER, COMMERCIAL_ONLY, matching="leasing@collinscommercial.example")
    fake.script(
        Role.DECIDER,
        {**ELIGIBLE, "instruction_like_fields": ["notes"]},
        matching="info@fitzroyproperty.example",
    )
    fake.by_default(Role.WRITER, FIRST_EMAIL)
    fake.by_default(Role.REVIEWER, PASSES)
    fake.script(Role.DECIDER, asked(COST, RATES), matching=T101_REPLY)
    fake.script(Role.WRITER, COST_ANSWERED, matching=T101_REPLY)
    fake.script(Role.DECIDER, asked(EXCLUSIVE), matching=T108_REPLY)
    return fake
