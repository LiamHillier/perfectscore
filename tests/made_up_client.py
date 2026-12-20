"""A small made-up Client, unlike Perfect Score in every file, to show nothing about Perfect Score
lives in code: other column names, rules, Hand-off topics, Skill and Fact sheet, no short line
under its name, and a do-not-contact list with no dates."""

from pathlib import Path

IDENTITY = """\
name = "Tidewater Home Loans"
sender_name = "Tidewater Home Loans"
sign_off = "Tidewater lending desk"
unsubscribe_line = "Reply no thanks and we will not write again."
first_email_subject = "A note from Tidewater Home Loans"
"""

RULES = """\
[columns]
id = "ref"
business = "company"
email = "mail"
category = "category"
pcode = "pcode"

[[field_rules]]
name = "Agents only"
field = "category"
operator = "is one of"
value = ["real estate agent", "conveyancer"]
reason = "Category is {value}"

[[field_rules]]
name = "Melbourne"
field = "pcode"
operator = "in ranges"
value = ["3000-3207"]
reason = "Postcode {value} is outside Melbourne"

[[judgement_rules]]
rule = "Skip an agency that sells only commercial property."

[handoffs]
topics = ["rates", "exclusivity"]

[draft_checks]
promise_wording = ["lowest rate"]

[stops]
keywords = ["no thanks"]
"""

SKILL = """\
---
name: tidewater-referrals
description: How Tidewater Home Loans writes to agents who could refer buyers.
---

# Writing for Tidewater

Keep it short. Never quote a rate.
"""

FACT_SHEET = """\
fact,detail
Who we are,Tidewater Home Loans is a mortgage broker in Melbourne.
What we do,We compare home loans from many lenders.
"""

DO_NOT_CONTACT = """\
email_domain
rivalhomes.example
"""


def make_tidewater(parent: Path) -> Path:
    """Write the made-up Client's folder under ``parent`` and return it."""
    folder = parent / "tidewater"
    folder.mkdir()
    for name, text in (
        ("identity.toml", IDENTITY),
        ("rules.toml", RULES),
        ("SKILL.md", SKILL),
        ("fact-sheet.csv", FACT_SHEET),
        ("do-not-contact.csv", DO_NOT_CONTACT),
    ):
        (folder / name).write_text(text, encoding="utf-8")
    return folder
