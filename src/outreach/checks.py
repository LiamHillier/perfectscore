"""Draft checks: the checks code runs on every Draft before the Reviewer sees it.

They are fixed in code and run for every Client. Only the promise wording comes from the
Client's rules file.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from outreach.domain import CheckResult


class DraftCheck(StrEnum):
    """The code checks, by the names a Draft's results carry. The same for every Client."""

    CLIENT_NAME = "Client's name"
    UNSUBSCRIBE_LINE = "Unsubscribe line"
    PROMISE_WORDING = "Promise wording"
    CUSTOMER_DETAILS = "Customer details"


@dataclass(frozen=True)
class DraftStandard:
    """What code holds every Draft of a Client to: its name and its unsubscribe line, as the
    identity file says they must appear, and the promise wording its rules file forbids."""

    client_name: str
    unsubscribe_line: str
    promise_wording: tuple[str, ...]

    def finish(self, body: str) -> tuple[str, tuple[CheckResult, ...]]:
        """A Draft's full text, ``body`` with the unsubscribe line appended by code (once: a
        body that already ends with it keeps it once), and every code check's result on it,
        passes included, in a fixed order."""
        text = f"{without_unsubscribe_line(body, self.unsubscribe_line)}\n\n{self.unsubscribe_line}"
        plain = _plain(text)
        return text, (
            _client_name(text, self.client_name),
            _unsubscribe_line(text, self.unsubscribe_line),
            _promise_wording(plain, self.promise_wording),
            _customer_details(plain),
        )


def without_unsubscribe_line(text: str, unsubscribe_line: str) -> str:
    """A Draft's text without the unsubscribe line code appends to it; the text as it is when it
    does not end with the line."""
    return text.rstrip().removesuffix(unsubscribe_line).rstrip() if unsubscribe_line else text


def _client_name(text: str, name: str) -> CheckResult:
    if name in text:
        return CheckResult(DraftCheck.CLIENT_NAME, True, f"Names {name}")
    return CheckResult(DraftCheck.CLIENT_NAME, False, f"Does not name {name}")


def _unsubscribe_line(text: str, line: str) -> CheckResult:
    if line in text:
        return CheckResult(DraftCheck.UNSUBSCRIBE_LINE, True, "Has the unsubscribe line")
    return CheckResult(DraftCheck.UNSUBSCRIBE_LINE, False, "The unsubscribe line is missing")


def _promise_wording(text: str, phrases: Sequence[str]) -> CheckResult:
    found = [phrase for phrase in phrases if _phrase(phrase).search(text)]
    if found:
        quoted = ", ".join(f'"{phrase}"' for phrase in found)
        return CheckResult(DraftCheck.PROMISE_WORDING, False, f"Uses promise wording: {quoted}")
    return CheckResult(DraftCheck.PROMISE_WORDING, True, "Uses no promise wording")


#: Asking for something to be handed over.
_HAND_OVER = (
    r"(?:send|sends|sending|e-?mail|e-?mails|e-?mailing|forward|forwarding|share|sharing"
    r"|pass(?:ing)?\s+(?:on|along)|provide|providing|attach|attaching|fill(?:ing)?\s+(?:in|out)"
    r"|give|giving|upload|uploading|submit|submitting|supply|supplying|let\s+us\s+have)"
)
#: Whose details: the business's customer.
_CUSTOMER = r"(?:their|his|her|(?:customer|client|applicant)s?(?:'s|')?)"
#: What about them: their personal or credit details.
_DETAILS = (
    r"(?:(?:full|personal|private|contact|credit|financial|bank|identity|phone|email|and|or)\s+)"
    r"{0,3}(?:details|information|names?|numbers?|address(?:es)?|dates?\s+of\s+birth|histor(?:y|ies)"
    r"|files?|reports?|scores?|statements?|payslips?|documents?|records?|identification)"
)
#: A request to hand over a customer's details: the asking word, a few words at most, then
#: whose details and which.
_DETAILS_REQUEST = re.compile(
    rf"\b{_HAND_OVER}(?:\s+[\w'-]+){{0,4}}?\s+{_CUSTOMER}\s+{_DETAILS}\b", re.IGNORECASE
)
#: Words that, just before the asking word, turn the request into its refusal: "you don't send
#: us their details", "there is no need to share their details", "never ask you to send ...".
_NEGATED = re.compile(
    r"(?:\b(?:not|never|without|instead\s+of|rather\s+than|no\s+need\s+to)|n't)"
    r"(?:\s+[\w']+){0,3}\s*$",
    re.IGNORECASE,
)


def _customer_details(text: str) -> CheckResult:
    """Fails a sentence asking for a customer's personal or credit details, and passes one
    that says not to send them."""
    asking = [sentence for sentence in _sentences(text) if _asks_for_details(sentence)]
    if asking:
        quoted = " ".join(f'"{sentence}"' for sentence in asking)
        reason = f"Asks for customer details: {quoted}"
        return CheckResult(DraftCheck.CUSTOMER_DETAILS, False, reason)
    return CheckResult(DraftCheck.CUSTOMER_DETAILS, True, "Asks for no customer details")


def _asks_for_details(sentence: str) -> bool:
    return any(
        not _NEGATED.search(sentence[: request.start()])
        for request in _DETAILS_REQUEST.finditer(sentence)
    )


def _sentences(text: str) -> list[str]:
    """Each sentence of the text on one line, its spacing made single."""
    pieces = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [" ".join(piece.split()) for piece in pieces if piece.strip()]


def _plain(text: str) -> str:
    """The text with curly apostrophes made straight, so wording matches however it is typed."""
    return text.replace("\u2019", "'").replace("\u2018", "'")


def _phrase(phrase: str) -> re.Pattern[str]:
    """A phrase as whole words, ignoring case and how much space is between them."""
    words = r"\s+".join(re.escape(word) for word in _plain(phrase).split())
    return re.compile(rf"(?<!\w){words}(?!\w)", re.IGNORECASE)
