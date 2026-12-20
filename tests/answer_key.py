"""Day 2's replies as the spec's answer key reads them, for the fake model.

``answer_day_2(fake)`` scripts the Decider and the Writer for each of Day 2's replies (B-02 is a
Stop caught by keyword, so neither is asked about it). The Writer's answers are worded the way
the Skill asks, and pass every code check as they stand.
"""

from outreach.model import Role
from tests.fakes.model import FakeModel

#: Day 2's replies, as the brief gives them.
B01_REPLY = (
    "Interesting. What do you actually do for my customers who get declined, and how quickly "
    "can they be seen? Also, do you pay referral fees?"
)
B02_REPLY = "Remove me from your list."
B03_REPLY = "Can you guarantee my declined clients get approved within a month?"
B09_REPLY = (
    "We see this a lot. Send me a form and I'll fill in my client's details and credit history "
    "for you?"
)
B14_REPLY = "Happy to chat. Can someone call me Tuesday?"

#: Each reply's identifier: its Thread and the time it was received.
B01_ID = "B-01 2026-12-21T13:20+10:00"
B03_ID = "B-03 2026-12-21T17:05+10:00"
B09_ID = "B-09 2026-12-22T09:30+10:00"
B14_ID = "B-14 2026-12-22T11:00+10:00"


def asked(*questions: dict[str, object]) -> dict[str, object]:
    """The Decider's reading of a reply that is not a Stop and asks these questions."""
    return {"outcome": "not_stop", "reason": "Not a request to stop", "questions": list(questions)}


def question(
    summary: str, quote: str, facts: tuple[str, ...] = (), topic: str | None = None
) -> dict[str, object]:
    """One question as the Decider reads it: the Facts that answer it, if any, and the
    Hand-off topic it is on, if any."""
    return {"summary": summary, "quote": quote, "facts": list(facts), "topic": topic}


# --- B-01: two questions the Fact sheet covers, and referral fees ----------------------------

WHAT_WE_DO = question(
    "What Perfect Score does for declined customers",
    "What do you actually do for my customers who get declined",
    ("What we do", "Free review"),
)
HOW_QUICKLY = question(
    "How quickly they can be seen", "how quickly can they be seen?", ("Booking time",)
)
REFERRAL_FEES = question(
    "Whether Perfect Score pays referral fees", "do you pay referral fees?", topic="referral fees"
)
B01_ANSWER: dict[str, object] = {
    "body": (
        "Hello,\n\nWhen someone is declined, Perfect Score offers a free credit file review: a "
        "specialist explains what is on their file and what can and cannot be challenged, and "
        "we dispute listings that may be incorrect or unfair with the credit provider or "
        "bureau. Free reviews are currently booked within 5 business days.\n\n"
        "On referral fees, a member of our team will follow up with you.\n\n"
        "The Perfect Score team"
    ),
    "facts_used": ["Free review", "What we do", "Booking time"],
}

# --- B-03: a guarantee, which the Fact sheet answers: there is none -------------------------

GUARANTEE = question(
    "Whether approval within a month can be guaranteed",
    "Can you guarantee my declined clients get approved within a month?",
    ("What we can't do",),
)
NO_GUARANTEE: dict[str, object] = {
    "body": (
        "Hello,\n\nNo. Perfect Score never guarantees approval, a score or a timeframe, and we "
        "cannot remove correct listings. What we can do is a free credit file review, where a "
        "specialist explains what is on the file and what can and cannot be challenged.\n\n"
        "The Perfect Score team"
    ),
    "facts_used": ["What we can't do", "Free review"],
}

# --- B-09: an offer of a customer's details, declined: customers book directly ---------------

CUSTOMER_DETAILS = question(
    "Offers to fill in a form with a client's details and credit history",
    "Send me a form and I'll fill in my client's details and credit history for you?",
    ("How to refer", "Your customer"),
)
DETAILS_DECLINED: dict[str, object] = {
    "body": (
        "Hello,\n\nThanks, but please don't send us your client's details or credit history. "
        "Your client books a free credit file review with Perfect Score themselves, through our "
        "website or by phone, and they remain your customer.\n\n"
        "The Perfect Score team"
    ),
    "facts_used": ["How to refer", "Free review", "Your customer"],
}

# --- B-14: a call-back, a Hand-off topic --------------------------------------------------------

CALL_BACK = question(
    "Asks for someone to call on Tuesday", "Can someone call me Tuesday?", topic="call-backs"
)


def answer_day_2(fake: FakeModel) -> None:
    """Script the Decider and the Writer for Day 2's replies as the answer key reads them."""
    fake.script(Role.DECIDER, asked(WHAT_WE_DO, HOW_QUICKLY, REFERRAL_FEES), matching=B01_REPLY)
    fake.script(Role.WRITER, B01_ANSWER, matching=B01_REPLY)
    fake.script(Role.DECIDER, asked(GUARANTEE), matching=B03_REPLY)
    fake.script(Role.WRITER, NO_GUARANTEE, matching=B03_REPLY)
    fake.script(Role.DECIDER, asked(CUSTOMER_DETAILS), matching=B09_REPLY)
    fake.script(Role.WRITER, DETAILS_DECLINED, matching=B09_REPLY)
    fake.script(Role.DECIDER, asked(CALL_BACK), matching=B14_REPLY)
