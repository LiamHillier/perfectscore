"""Draft checks: the checks code runs on every Draft before the Reviewer sees it.

They are fixed in code and run for every Client. Only the promise wording comes from the
Client's rules file.

Every check reads the text as it shows: without invisible format characters (Unicode's category
Cf, such as a soft hyphen, a zero-width space or joiner, or a direction mark), in Unicode's NFKC
form (so a full-width letter reads as the letter), and with curly quotes and apostrophes made
straight. So no wording hides from a check behind characters a reader does not see, and wording
matches however it is typed. Code also removes those invisible characters from every Draft's
body, the Writer's or a person's: an email has no use for them.
"""

import re
import unicodedata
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
        """A Draft's full text, ``body`` without invisible format characters and with the
        unsubscribe line appended by code, and every code check's result on it, passes included,
        in a fixed order. The line appears once, at the end: a body that already holds it,
        anywhere and however typed (see :func:`without_unsubscribe_line`), keeps it only there.
        """
        visible = _visible(body)
        line = self.unsubscribe_line
        text = f"{without_unsubscribe_line(visible, line)}\n\n{line}"
        shown = _as_shown(text)
        return text, (
            _client_name(shown, self.client_name),
            _unsubscribe_line(shown, line),
            _promise_wording(shown, self.promise_wording),
            _customer_details(shown),
        )


def without_unsubscribe_line(text: str, unsubscribe_line: str) -> str:
    """A Draft's text without the unsubscribe line code appends to it, wherever the line is in
    the text and however it was typed: in other spacing or case, with other closing punctuation,
    or with curly quotes for straight ones. Where it was, the text keeps one break of the kind
    around it (a paragraph's, a line's or a space). The text as it is, but for space at its end,
    when it does not hold the line."""
    if not unsubscribe_line:
        return text
    kept = []
    end = 0
    # Straightening quotes changes no position, so a span found in it is the text's own.
    for found in _line_anywhere(unsubscribe_line).finditer(_straight_quotes(text)):
        start = len(text[: found.start()].rstrip())
        stop = len(text) - len(text[found.end() :].lstrip())
        space = (text[start : found.start()], text[found.end() : stop])
        kept += [text[end:start], "" if start == 0 or stop == len(text) else _break(*space)]
        end = stop
    return "".join([*kept, text[end:]]).rstrip()


def _line_anywhere(line: str) -> re.Pattern[str]:
    """The unsubscribe line, once or several times running, in a text with straight quotes: its
    words in order, however spaced and in any case, and any closing punctuation for its own."""
    core = re.sub(r"\W+$", "", _straight_quotes(line)) or line
    words = r"\s+".join(re.escape(word) for word in core.split())
    once = rf"(?<!\w){words}[^\w\s]*(?!\w)"
    return re.compile(rf"{once}(?:\s*{once})*", re.IGNORECASE)


def _break(before: str, after: str) -> str:
    """The largest break in the space either side of where the unsubscribe line was: a
    paragraph's, a line's or a space."""
    return "\n" * min(max(before.count("\n"), after.count("\n")), 2) or " "


def _client_name(text: str, name: str) -> CheckResult:
    if _as_shown(name) in text:
        return CheckResult(DraftCheck.CLIENT_NAME, True, f"Names {name}")
    return CheckResult(DraftCheck.CLIENT_NAME, False, f"Does not name {name}")


def _unsubscribe_line(text: str, line: str) -> CheckResult:
    if _as_shown(line) in text:
        return CheckResult(DraftCheck.UNSUBSCRIBE_LINE, True, "Has the unsubscribe line")
    return CheckResult(DraftCheck.UNSUBSCRIBE_LINE, False, "The unsubscribe line is missing")


def _promise_wording(text: str, phrases: Sequence[str]) -> CheckResult:
    found = [phrase for phrase in phrases if _phrase(phrase).search(text)]
    if found:
        quoted = ", ".join(f'"{phrase}"' for phrase in found)
        return CheckResult(DraftCheck.PROMISE_WORDING, False, f"Uses promise wording: {quoted}")
    return CheckResult(DraftCheck.PROMISE_WORDING, True, "Uses no promise wording")


#: Asking for something to be handed over. Handing it to "you", the reader, is offering it.
_HAND_OVER = (
    r"(?:send|sends|sending|e-?mail|e-?mails|e-?mailing|forward|forwarding|share|sharing"
    r"|pass(?:ing)?\s+(?:on|along)|provide|providing|attach|attaching|fill(?:ing)?\s+(?:in|out)"
    r"|give|giving|upload|uploading|submit|submitting|supply|supplying|let\s+us\s+have)"
    r"(?!\s+you\b)"
)
#: The people a business serves, named by what they are to it.
_SERVED = (
    r"(?:customer|client|applicant|tenant|renter|buyer|borrower|member|patient|(?:home)?owner"
    r"|landlord|vendor|seller|resident)s?"
)
#: People named by no tie to the business. Named before their details, they need the "'s"
#: ("anyone's details"), since "give people details" hands details to them.
_ANYONE = r"(?:anyone|anybody|everyone|everybody|people)"
#: Whose details, named before them: "their", "your tenants'", "anyone's".
_WHOSE = rf"(?:their|his|her|{_SERVED}(?:'s|')?|{_ANYONE}'s)"
#: What about them: their personal or credit details, or a list of them.
_DETAILS = (
    r"(?:(?:full|personal|private|contact|credit|financial|bank|identity|phone|email|and|or)\s+)"
    r"{0,3}(?:details|information|names?|numbers?|address(?:es)?|dates?\s+of\s+birth|histor(?:y|ies)"
    r"|files?|reports?|scores?|statements?|payslips?|documents?|records?|identification"
    r"|lists?|spreadsheets?|database)"
)
#: Of whom, named after them: "of anyone moving out", "of your declined clients", "of each
#: buyer"; at most a determiner and one more word before them, and never "of our ...".
_OF_WHOM = (
    r"of\s+(?:(?:your|their|his|her|the|any|all|each|every|those|these|other|some|a|an)\s+)?"
    rf"(?:(?!(?:our|my)\b)[\w'-]+\s+)?(?:{_SERVED}|{_ANYONE})"
)
#: A request to hand over customers' details: the asking word, a few words at most, then whose
#: details and which, or which details and of whom.
_DETAILS_REQUEST = re.compile(
    rf"\b{_HAND_OVER}(?:\s+[\w'-]+){{0,4}}?\s+(?:{_WHOSE}\s+{_DETAILS}|{_DETAILS}\s+{_OF_WHOM})\b",
    re.IGNORECASE,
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


def _visible(text: str) -> str:
    """The text without invisible format characters (Unicode's category Cf)."""
    return "".join(char for char in text if unicodedata.category(char) != "Cf")


def _as_shown(text: str) -> str:
    """The text as every check reads it: visible, in NFKC form, with its quotes straight."""
    return _straight_quotes(unicodedata.normalize("NFKC", _visible(text)))


def _straight_quotes(text: str) -> str:
    """The text with curly quotes and apostrophes made straight, one character for one."""
    return text.translate(_STRAIGHT)


_STRAIGHT = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'})


def _phrase(phrase: str) -> re.Pattern[str]:
    """A phrase as whole words, ignoring case and how much space is between them."""
    words = r"\s+".join(re.escape(word) for word in _as_shown(phrase).split())
    return re.compile(rf"(?<!\w){words}(?!\w)", re.IGNORECASE)
