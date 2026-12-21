"""Rules: Field rules decided exactly in code, the Guarantees (see ADR 0001), and the keyword
check that catches a Stop.

The Guarantees find a Business by its email domain through :func:`business_of` and
:func:`on_do_not_contact`, which ask addresses.py's ``same_business``: a domain and its subdomains
are one Business, on the do-not-contact list, in a Stop, and when Claimed or Contacted.
"""

import re
from collections import Counter
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from outreach.addresses import AddressProblem, EmailAddress, same_business
from outreach.domain import (
    Business,
    BusinessState,
    Decision,
    ItemKind,
    Outcome,
    Prospect,
    RuleFailure,
    thread_key,
)

# --- Field rule operators -----------------------------------------------------------------

#: A Field rule's value as a rules file gives it.
type RuleValue = str | list[str] | None


@dataclass(frozen=True)
class IsOneOf:
    """Passes a value in the list. Case and surrounding space are ignored."""

    values: frozenset[str]

    def passes(self, actual: str) -> bool:
        return _normal(actual) in self.values


@dataclass(frozen=True)
class IsNotOneOf:
    """Passes a value not in the list. Case and surrounding space are ignored."""

    values: frozenset[str]

    def passes(self, actual: str) -> bool:
        return _normal(actual) not in self.values


@dataclass(frozen=True)
class InRanges:
    """Passes a whole number inside any of the ranges, both ends included."""

    ranges: tuple[tuple[int, int], ...]

    def passes(self, actual: str) -> bool:
        try:
            number = int(actual.strip())
        except ValueError:
            return False
        return any(low <= number <= high for low, high in self.ranges)


@dataclass(frozen=True)
class Equals:
    """Passes the one value. Case and surrounding space are ignored."""

    value: str

    def passes(self, actual: str) -> bool:
        return _normal(actual) == self.value


@dataclass(frozen=True)
class IsNotEmpty:
    """Passes any value that is not blank."""

    def passes(self, actual: str) -> bool:
        return actual.strip() != ""


type Check = IsOneOf | IsNotOneOf | InRanges | Equals | IsNotEmpty


class Operator(StrEnum):
    """A Field rule's test, spelt as a rules file writes it. The set is fixed in code."""

    IS_ONE_OF = "is one of"
    IS_NOT_ONE_OF = "is not one of"
    IN_RANGES = "in ranges"
    EQUALS = "equals"
    IS_NOT_EMPTY = "is not empty"


class ValueKind(StrEnum):
    """What a Field rule's value is, as its operator takes it."""

    LIST = "list"
    ONE = "one"
    NONE = "none"


#: The operators a Field rule can use, in the order a person is shown them.
OPERATORS = tuple(Operator)

#: What each operator takes as its value: "in ranges" takes ranges such as "1000-1999".
OPERATOR_TAKES = {
    Operator.IS_ONE_OF: ValueKind.LIST,
    Operator.IS_NOT_ONE_OF: ValueKind.LIST,
    Operator.IN_RANGES: ValueKind.LIST,
    Operator.EQUALS: ValueKind.ONE,
    Operator.IS_NOT_EMPTY: ValueKind.NONE,
}


def operators_taking(kind: ValueKind) -> str:
    """The operators that take a value of ``kind``, quoted, as a sentence lists them, such as
    '"is one of", "is not one of" and "in ranges"'."""
    quoted = [f'"{operator}"' for operator in OPERATORS if OPERATOR_TAKES[operator] is kind]
    return quoted[0] if len(quoted) == 1 else f"{', '.join(quoted[:-1])} and {quoted[-1]}"


def build_check(operator: str, value: RuleValue) -> Check:
    """The check a rules file entry describes. Raises ValueError naming what is wrong."""
    try:
        known = Operator(operator)
    except ValueError:
        raise ValueError(
            f"unknown operator {operator!r}; the operators are: {', '.join(OPERATORS)}"
        ) from None
    match known:
        case Operator.IS_ONE_OF:
            return IsOneOf(frozenset(_normal(text) for text in _as_list(known, value)))
        case Operator.IS_NOT_ONE_OF:
            return IsNotOneOf(frozenset(_normal(text) for text in _as_list(known, value)))
        case Operator.IN_RANGES:
            return InRanges(tuple(_parse_range(text) for text in _as_list(known, value)))
        case Operator.EQUALS:
            if not isinstance(value, str):
                raise ValueError(f"{operator!r} needs a single value")
            return Equals(_normal(value))
        case Operator.IS_NOT_EMPTY:
            if value is not None:
                raise ValueError(f"{operator!r} takes no value")
            return IsNotEmpty()


def _normal(text: str) -> str:
    return text.strip().casefold()


def _as_list(operator: str, value: RuleValue) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{operator!r} needs a list of values")
    return value


def _parse_range(text: str) -> tuple[int, int]:
    low, _, high = text.partition("-")
    try:
        bounds = (int(low), int(high or low))
    except ValueError:
        raise ValueError(f"{text!r} is not a range like '1000-1999'") from None
    if bounds[0] > bounds[1]:
        raise ValueError(f"{text!r} runs backwards")
    return bounds


# --- Field rules and Guarantees -----------------------------------------------------------

#: The Guarantees, as a person reads them. They hold for every Client, whatever its rules file
#: says, and no file or setting switches one off. The code that keeps each is here and in the
#: core: check_prospects and contact_refusal, the processed-item keys, approval as the only
#: writer to the Outbox, and the Fact sheet check that starts every run.
GUARANTEES = (
    "A Business is never Claimed or Contacted twice.",
    "A Stop is permanent.",
    "The do-not-contact list is honoured.",
    "Only a person's approval writes to the Outbox.",
    "No Fact sheet means no Drafts.",
)


class SystemRule(StrEnum):
    """The names decisions carry when no Field rule decided them. The same for every Client."""

    #: A Prospect's id is blank, so it could name no Thread.
    NO_ID = "No Prospect id"
    #: A Prospect's id is an earlier row's in the same list, or names another Business's Thread.
    ONE_BUSINESS_PER_ID = "One Business per id"
    NO_EMAIL = "No email address"
    #: A Prospect's email cell holds more than one address, and which to write to is never
    #: guessed.
    SEVERAL_EMAILS = "More than one email address"
    DO_NOT_CONTACT = "Do-not-contact list"
    ONE_CONTACT_PER_BUSINESS = "One contact per Business"
    ALL_PASSED = "Passed all rules"
    DECIDER_UNSURE = "Decider unsure"
    #: The Business is Suppressed by a Stop, so is never contacted again.
    SUPPRESSED = "Suppressed"
    #: A reply held one of the rules file's Stop keywords.
    STOP_KEYWORD = "Stop keyword"
    #: The Decider read a reply that held no Stop keyword, and decided whether it is a Stop.
    STOP_DECIDER = "Stop (Decider)"
    #: A reply named a Thread that does not exist, or one the pipeline never emailed in.
    UNKNOWN_THREAD = "Unknown Thread"
    #: A reply's questions were all answered from the Fact sheet.
    FACT_SHEET = "Fact sheet"
    #: A reply asked a question on one of the rules file's Hand-off topics.
    HANDOFF_TOPIC = "Hand-off topic"
    #: A reply asked a question the Fact sheet does not cover, on no Hand-off topic.
    NOT_ON_FACT_SHEET = "Not on the Fact sheet"
    #: A reply that is not a Stop asked nothing, so it went to a person.
    NOTHING_ASKED = "Nothing asked"
    #: The item's Draft failed a code check, so it went to a person.
    DRAFT_CHECK = "Draft check"
    #: The item's Draft failed the Reviewer, so it went to a person.
    REVIEWER = "Reviewer"
    #: A model gave no usable answer about the item, so it was deferred.
    MODEL_ERROR = "Model error"
    #: A person changed the item's Thread while the run was drafting for it, so it was deferred.
    THREAD_CHANGED = "Thread changed"
    FACT_CHANGE = "Fact change"
    WITHDRAWN = "Withdrawn"


@dataclass(frozen=True)
class FieldRule:
    """One Field rule from a rules file, as a run reads it: checked, with the test it runs. A
    rule as a person edits it, before the run's reader checks it, is ``SetupFieldRule``."""

    name: str
    field: str
    check: Check
    #: The one-line reason for a skip; ``{value}`` becomes the Prospect's value for the field.
    reason: str
    #: The operator and value as the rules file writes them, which ``check`` was built from.
    operator: Operator
    value: RuleValue
    #: Whether a later list naming a Business with a Draft waiting, in a row that fails it,
    #: withdraws that Draft. True unless the rules file opts out, as a rule about the contact
    #: (not the Business itself) does: another contact failing it says nothing of the Business.
    withdraws_queued_draft: bool = True

    def failure(self, prospect: Prospect) -> RuleFailure | None:
        value = prospect.fields[self.field]
        if self.check.passes(value):
            return None
        return RuleFailure(rule=self.name, reason=self.reason.replace("{value}", value))


def check_prospects(
    prospects: Sequence[Prospect],
    field_rules: Sequence[FieldRule],
    do_not_contact: Set[str],
    businesses: Mapping[str, Business],
    threads: Mapping[str, Business],
) -> list[Decision]:
    """Decide each Prospect, in list order, in code alone: no model is asked.

    A Prospect's id is checked first, since it names the Business's Thread if the Prospect is
    drafted for: a blank one is refused, and so is one already used, ignoring case, by an earlier
    row of the list (the first row with it is kept) or by another Business's Thread. Then the
    Client's Field rules run, in file order, then the Guarantees, which hold for every Client
    whatever its rules file says: an email cell giving no one address is refused, as is a
    Business on the do-not-contact list, Suppressed, already Claimed or Contacted, or with an
    earlier Prospect in the list. The first failure decides the skip; all are kept.

    ``do_not_contact`` holds lower-cased email domains; ``businesses`` holds every Business
    already drafted for, by domain; ``threads`` holds every Thread memory names, by its id, with
    its Business (``Memory.named_threads``). A domain and its subdomains are one Business.

    Each decision's item id is its Prospect's id, but for a row repeating an earlier row's id,
    which a number tells apart (``X-1 #2``), so that every decision in a list has its own.
    """
    owners = {thread_key(name): business for name, business in threads.items()}
    first_with_id: dict[str, Prospect] = {}
    first_of_business: list[tuple[str, Prospect]] = []
    item_ids = _item_ids(prospects)
    decisions = []
    for prospect, item_id in zip(prospects, item_ids, strict=True):
        address = prospect.address
        domain = address.domain if isinstance(address, EmailAddress) else None
        failures = _id_failures(prospect, domain, first_with_id, owners)
        failures += [
            failure for rule in field_rules if (failure := rule.failure(prospect)) is not None
        ]
        if address is AddressProblem.SEVERAL:
            failures.append(
                RuleFailure(
                    SystemRule.SEVERAL_EMAILS,
                    f'"{prospect.fields["email"].strip()}" holds more than one email address; '
                    "which to write to is never guessed",
                )
            )
        elif domain is None:
            failures.append(
                RuleFailure(SystemRule.NO_EMAIL, "No email address to identify the Business by")
            )
        else:
            if on_do_not_contact(domain, do_not_contact):
                failures.append(
                    RuleFailure(SystemRule.DO_NOT_CONTACT, "On the do-not-contact list")
                )
            first = next((p for d, p in first_of_business if same_business(d, domain)), None)
            if (known := business_of(domain, businesses)) is not None and (
                known.state is BusinessState.SUPPRESSED
            ):
                reason = f"Same Business as {known.thread}, Suppressed by a Stop"
                failures.append(RuleFailure(SystemRule.SUPPRESSED, reason))
            elif known is not None:
                failures.append(
                    RuleFailure(
                        SystemRule.ONE_CONTACT_PER_BUSINESS,
                        f"Same Business as {known.thread}, already {known.state.capitalize()}",
                    )
                )
            elif first is not None:
                failures.append(
                    RuleFailure(SystemRule.ONE_CONTACT_PER_BUSINESS, f"Same Business as {first.id}")
                )
            # A row whose id is refused is no row of its Business: a later one may be drafted.
            if first is None and not _refuses_id(failures):
                first_of_business.append((domain, prospect))
        decisions.append(_decision(prospect, item_id, tuple(failures)))
    return decisions


def _id_failures(
    prospect: Prospect,
    domain: str | None,
    first_with_id: dict[str, Prospect],
    owners: Mapping[str, Business],
) -> list[RuleFailure]:
    """Why a Prospect's id can't name its Business's Thread, if it can't: it is blank, an earlier
    row of the list has it (that row is kept, and is added to ``first_with_id`` here), or it names
    another Business's Thread. A Thread whose Business has no known domain, such as one a reply
    named before any Business had it, is no other Business's."""
    key = thread_key(prospect.id)
    if not key:
        return [RuleFailure(SystemRule.NO_ID, "No Prospect id to name its Thread by")]
    if (first := first_with_id.setdefault(key, prospect)) is not prospect:
        return [
            RuleFailure(
                SystemRule.ONE_BUSINESS_PER_ID,
                f"{prospect.id} is also the id of an earlier row of the list "
                f"({first.business_name})",
            )
        ]
    owner = owners.get(key)
    if owner is None or not owner.domain or domain is None or same_business(owner.domain, domain):
        return []
    return [
        RuleFailure(
            SystemRule.ONE_BUSINESS_PER_ID,
            f"{prospect.id} already names Thread {owner.thread}, of {owner.name} ({owner.domain})",
        )
    ]


def _refuses_id(failures: Sequence[RuleFailure]) -> bool:
    refusing = (SystemRule.NO_ID, SystemRule.ONE_BUSINESS_PER_ID)
    return any(failure.rule in refusing for failure in failures)


def _item_ids(prospects: Sequence[Prospect]) -> list[str]:
    """Each Prospect's decision's item id, in list order: its id, but for a row repeating an
    earlier row's id (ignoring case), which is told apart by a number, as a repeated reply is:
    ``X-1 #2`` for the second ``X-1``. No two are the same, whatever ids the list gives."""
    taken = {prospect.id for prospect in prospects}
    seen: Counter[str] = Counter()
    item_ids = []
    for prospect in prospects:
        seen[key := thread_key(prospect.id)] += 1
        if seen[key] == 1:
            item_ids.append(prospect.id)
            continue
        number = seen[key]
        while (item_id := f"{prospect.id} #{number}".strip()) in taken:
            number += 1
        taken.add(item_id)
        item_ids.append(item_id)
    return item_ids


def business_of(domain: str, businesses: Mapping[str, Business]) -> Business | None:
    """The Business memory holds that an email domain is: one whose domain is the same Business
    (addresses.py's ``same_business``), a Suppressed one first, then the domain's own record.
    None when memory holds none. ``businesses`` holds every Business drafted for or contacted,
    by domain."""
    same = [business for business in businesses.values() if same_business(business.domain, domain)]
    return next(
        (business for business in same if business.state is BusinessState.SUPPRESSED),
        businesses.get(domain) or next(iter(same), None),
    )


def on_do_not_contact(domain: str, do_not_contact: Set[str]) -> bool:
    """Whether an email domain's Business is on the do-not-contact list: the list names the
    domain, a domain it is a subdomain of, or one of its subdomains. ``do_not_contact`` holds
    lower-cased email domains."""
    return domain in do_not_contact or any(
        same_business(domain, listed) for listed in do_not_contact
    )


def contact_refusal(business: Business, do_not_contact: Set[str]) -> str | None:
    """Why the Guarantees forbid contacting a Business now, in one line; None if they don't.

    Approval asks this again at the moment of approval, so a Business Suppressed since its
    Draft was queued is never contacted. ``do_not_contact`` holds lower-cased email domains, and
    each covers its subdomains and the domains it is a subdomain of (:func:`on_do_not_contact`).
    Memory holds the Stop again as a backstop (the trigger ``a_stop_is_permanent`` in
    memory.py), refusing any write that would lift it.
    """
    if business.state is BusinessState.SUPPRESSED:
        return f"{business.name} is Suppressed: it asked not to be contacted"
    if on_do_not_contact(business.domain, do_not_contact):
        return f"{business.name} is on the do-not-contact list"
    return None


def logged_contact_refusal(
    name: str, domain: str, known: Business | None, do_not_contact: Set[str]
) -> str | None:
    """Why the Guarantees forbid logging a contact made outside the pipeline with a Business, in
    one line; None if they don't.

    ``known`` is the Business as memory holds it (:func:`business_of`), None when it was never
    drafted for or contacted. A Business already Claimed or Contacted is never Claimed or
    Contacted twice; a Suppressed one, or one on the do-not-contact list, is never contacted.
    """
    if known is None:
        return (
            f"{name} is on the do-not-contact list"
            if on_do_not_contact(domain, do_not_contact)
            else None
        )
    if (refusal := contact_refusal(known, do_not_contact)) is not None:
        return refusal
    return (
        f"{known.name} is already {known.state.capitalize()} (Thread {known.thread}): "
        "a Business is never Claimed or Contacted twice"
    )


def stop_keyword(message: str, keywords: Sequence[str]) -> str | None:
    """The first of the Client's Stop keywords a reply holds in its sender's own words (see
    :func:`own_words`), as the rules file spells it; None if it holds none. A keyword in text
    the reply quotes, such as the unsubscribe line of the Client's own email, is not the
    sender's asking.

    A keyword matches as whole words, ignoring case, however the spaces between its words
    fall, with a curly apostrophe matching a straight one.
    """
    text = _plain(own_words(message))
    for keyword in keywords:
        if re.search(rf"(?<!\w){re.escape(_plain(keyword))}(?!\w)", text):
            return keyword
    return None


def _plain(text: str) -> str:
    return " ".join(text.replace("\u2019", "'").replace("\u2018", "'").casefold().split())


#: The header a mail program writes over the text it quotes, such as "On Mon, 21 Dec 2026 at
#: 16:30, Sam Lee <sam@example.com> wrote:".
_QUOTE_HEADER = re.compile(r"On\s.*,.*\swrote:", re.IGNORECASE)
#: The line Outlook writes over the whole message a reply quotes.
_ORIGINAL_MESSAGE = re.compile(r"-{2,}\s*Original Message\s*-{2,}", re.IGNORECASE)
#: The first two lines of the header block Outlook writes over the message a reply quotes, as
#: plain text gives them, sometimes starred.
_OUTLOOK_FROM = re.compile(r"\*?From:\*?\s.*", re.IGNORECASE)
_OUTLOOK_SENT = re.compile(r"\*?(Sent|Date):\*?\s.*", re.IGNORECASE)
#: A line of underscores or dashes, as Outlook draws over its header block.
_RULE_LINE = re.compile(r"_{3,}|-{3,}")


def own_words(message: str) -> str:
    """The sender's own words in a reply: its message without the text it quotes.

    Left out are every line starting with ">", as mail programs mark a quoted line; each quote
    header line, "On <date>, <someone> wrote:" (such as "On Mon, 21 Dec 2026 at 16:30, Sam Lee
    <sam@example.com> wrote:"), even when the mail program wrapped it onto a second line; and
    everything from an Outlook-style header to the end of the message: a "-----Original
    Message-----" line, or a "From:" line followed by a "Sent:" (or "Date:") line, with a line of
    underscores or dashes just above it. Everything else is the sender's own and kept as
    written, above a quote or below it.
    """
    lines = message.splitlines()
    kept: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        following = lines[index + 1].strip() if index + 1 < len(lines) else ""
        if _ORIGINAL_MESSAGE.fullmatch(line) or (
            _OUTLOOK_FROM.fullmatch(line) and _OUTLOOK_SENT.fullmatch(following)
        ):
            while kept and not kept[-1].strip():
                kept.pop()
            if kept and _RULE_LINE.fullmatch(kept[-1].strip()):
                kept.pop()
            break
        if line.startswith(">") or _QUOTE_HEADER.fullmatch(line):
            index += 1
        elif _QUOTE_HEADER.fullmatch(f"{line} {following}") and not (
            following.startswith(">") or _QUOTE_HEADER.fullmatch(following)
        ):
            # A header the mail program wrapped, ending "... wrote:" on the line after.
            index += 2
        else:
            kept.append(lines[index])
            index += 1
    return "\n".join(kept).strip()


def closure(
    business: Business,
    prospects: Sequence[Prospect],
    field_rules: Sequence[FieldRule],
    listed_on: date,
) -> str | None:
    """Why a later list says a Business no longer holds, in one line; None if it doesn't.

    It does when a row of the list at the Business (at its domain or one that is the same
    Business) fails a Field rule about the Business itself (one marked as withdrawing a queued
    Draft), such as whether it still trades.
    """
    for prospect in prospects:
        if prospect.domain is None or not same_business(prospect.domain, business.domain):
            continue
        for rule in field_rules:
            if rule.withdraws_queued_draft and (failure := rule.failure(prospect)) is not None:
                return (
                    f"{prospect.id} in the list of {listed_on.isoformat()} fails {failure.rule}: "
                    f"{failure.reason}"
                )
    return None


def _decision(prospect: Prospect, item_id: str, failures: tuple[RuleFailure, ...]) -> Decision:
    if failures:
        outcome, rule, reason = Outcome.SKIP, failures[0].rule, failures[0].reason
    else:
        outcome, rule, reason = Outcome.ELIGIBLE, SystemRule.ALL_PASSED, "Eligible"
    return Decision(
        item_kind=ItemKind.PROSPECT,
        item_id=item_id,
        subject=prospect.business_name,
        outcome=outcome,
        rule=rule,
        reason=reason,
        failures=failures,
    )
