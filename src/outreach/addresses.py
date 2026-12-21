"""Email addresses, and the Business each names.

A Business is identified by its email domain, and a domain and its subdomains are the same
Business. Everything that names a Business by an address or a domain reads it here:

- :func:`read_address` reads a business list's email cell into one bare address, or says why it
  gives none. It strips a display name and the angle brackets around the address, quotes, a
  parenthesised comment, a ``mailto:`` prefix and any ``?query``, and a trailing dot on the
  domain, and lower-cases the domain. A cell holding more than one address gives none: which to
  write to is never guessed.
- :func:`read_domain` reads what names a Business elsewhere, such as a do-not-contact entry or
  the address of a contact logged from outside the pipeline: an address, a bare domain, or
  ``@domain``, all into the domain.
- :func:`same_business` says whether two email domains are the same Business. Every Guarantee
  check (the do-not-contact list, a Stop, Claimed and Contacted) asks it, and nothing else
  compares domains.

Nothing here reads a file or memory.
"""

import re
from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True)
class EmailAddress:
    """One bare email address: its local part as written, and its domain, lower-cased and
    without a trailing dot."""

    local: str
    domain: str

    def __str__(self) -> str:
        return f"{self.local}@{self.domain}"


class AddressProblem(StrEnum):
    """Why some text gives no one email address or domain."""

    #: Nothing where an address or a domain goes: blank, or nothing after its "@".
    MISSING = "no email address"
    #: Text that reads as no email address or domain.
    NOT_AN_ADDRESS = "not an email address"
    #: More than one address. Which one is meant is never guessed.
    SEVERAL = "more than one email address"


#: A parenthesised comment, such as "(Sales)".
_COMMENT = re.compile(r"\([^()]*\)")
#: A link's scheme, before the address.
_MAILTO = re.compile(r"mailto:", re.IGNORECASE)
#: A link's query, after the address, such as "?subject=hi".
_QUERY = re.compile(r"\?\S*")
#: Anything written as an address: a local part, "@" and a domain, each running up to a space,
#: a bracket, a quote or a separator.
_WRITTEN = re.compile(r"""[^\s<>()\[\]{},;:"'`@]+@[^\s<>()\[\]{},;:"'`@/]+""")
#: What surrounds a bare domain: space, quotes and brackets.
_AROUND = " \t\r\n\"'`<>[]{}"
#: One label of a domain: letters and digits, with hyphens inside.
_LABEL = re.compile(r"[^\W_](?:(?:[^\W_]|-)*[^\W_])?")


def read_address(cell: str) -> EmailAddress | AddressProblem:
    """The one bare address an email cell gives, as the module describes, or why it gives none.

    ``"Sales <Sales@X.example.>"``, ``mailto:Sales@x.example?subject=hi`` and
    ``"Sales@x.example" (Sales)`` all give ``Sales@x.example``. The same address written twice,
    as in ``sales@x.example <sales@x.example>``, is one address.
    """
    text = _cleaned(cell)
    found: dict[str, EmailAddress] = {}
    for written in _WRITTEN.findall(text):
        address = _normal_address(written)
        found.setdefault(str(address).casefold(), address)
    if len(found) > 1:
        return AddressProblem.SEVERAL
    if not found:
        return _missing_or_not(text)
    [address] = found.values()
    if not _is_domain(address.domain):
        return AddressProblem.NOT_AN_ADDRESS
    return address


def read_domain(text: str) -> str | AddressProblem:
    """The email domain that names a Business in ``text``, lower-cased and without a trailing
    dot, or why it names none: the domain of an address read as :func:`read_address` reads one,
    or ``text`` as a bare domain, also written ``@domain``."""
    address = read_address(text)
    if isinstance(address, EmailAddress):
        return address.domain
    if address is AddressProblem.SEVERAL:
        return address
    bare = _cleaned(text).strip(_AROUND).removeprefix("@")
    domain = bare.lower().removesuffix(".")
    if "@" not in bare and _is_domain(domain):
        return domain
    return _missing_or_not(_cleaned(text))


def same_business(domain: str, other: str) -> bool:
    """Whether two email domains are the same Business: the same domain, or one a subdomain of
    the other, by whole labels. ``mail.x.example`` and ``x.example`` are one Business, in either
    order; ``notx.example`` and ``x.example`` are not, and neither are two subdomains of one
    domain, such as ``mail.x.example`` and ``shop.x.example``, unless that domain is known too:
    which part of a domain names a business can't be told from the domain alone. A blank domain
    is no Business's. Case and a trailing dot are ignored."""
    one, two = _normal_domain(domain), _normal_domain(other)
    if not one or not two:
        return False
    return one == two or one.endswith(f".{two}") or two.endswith(f".{one}")


def _cleaned(text: str) -> str:
    """The text without comments, link schemes and link queries."""
    return _QUERY.sub(" ", _MAILTO.sub(" ", _COMMENT.sub(" ", text)))


def _normal_address(written: str) -> EmailAddress:
    local, _, domain = written.rpartition("@")
    return EmailAddress(local, _normal_domain(domain))


def _normal_domain(domain: str) -> str:
    return domain.strip().lower().removesuffix(".")


def _is_domain(domain: str) -> bool:
    """Whether the text is a domain of two labels or more."""
    labels = domain.split(".")
    return len(labels) >= 2 and all(_LABEL.fullmatch(label) for label in labels)


def _missing_or_not(text: str) -> AddressProblem:
    """Why text with no address in it gives none: nothing given, or something else given."""
    given = text.strip(_AROUND)
    if not given or given.endswith("@"):
        return AddressProblem.MISSING
    return AddressProblem.NOT_AN_ADDRESS
