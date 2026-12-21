"""The rules file, ``rules.toml``: the column mapping, the Field rules, the Judgement rules, and
the words and topics a run works by (ADR 0001).

Read as a run reads it, it is ``Rules``: each Field rule a ``FieldRule`` with the test it runs. As
a person edits it (on Setup, in New Client's review, and as the Brief reader proposes it) it is
``SetupRules``, which holds what was typed so it can be shown and fixed beside the part it is in.
The file is written from ``SetupRules`` with the comments that explain each part, and read back
to check it.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from outreach.own_files import RULES_FILE, ClientFolderError
from outreach.rules import (
    OPERATORS,
    FieldRule,
    Operator,
    RuleValue,
    ValueKind,
    build_check,
    operators_taking,
)
from outreach.toml_files import read_toml, toml_key, toml_list, toml_string

#: Fields the column mapping must name: the pipeline itself needs them.
REQUIRED_FIELDS = ("id", "business", "email")


@dataclass(frozen=True)
class Rules:
    """The Client's rules file, validated."""

    #: Field name -> the column of the Prospect list that holds it.
    columns: Mapping[str, str]
    #: In file order, which is the order they run in.
    field_rules: tuple[FieldRule, ...]
    #: Plain sentences the Decider applies, in file order.
    judgement_rules: tuple[str, ...]
    #: Names of Facts the Writer is never shown when it writes a first email, in file order.
    first_email_leaves_out: tuple[str, ...]
    #: Phrases no Draft may use, because they promise what the Client cannot.
    promise_wording: tuple[str, ...]
    #: Words and phrases that make a reply a Stop, caught in code before any model is asked.
    stop_keywords: tuple[str, ...] = ()
    #: What a reply may ask about that always goes to a person, never answered from the Fact
    #: sheet, as the rules file names them.
    handoff_topics: tuple[str, ...] = ()


@dataclass(frozen=True)
class SetupFieldRule:
    """A Field rule as the rules file writes it."""

    name: Annotated[str, Field(description="What the rule is called, in a few words.")]
    #: The field it checks, by the name the rules use.
    field: Annotated[str, Field(description="The mapped field it checks.")]
    operator: Operator
    #: A list, one value, or none, as the operator takes.
    value: Annotated[
        RuleValue,
        Field(
            description=(
                f"A list for {operators_taking(ValueKind.LIST)}; one value for "
                f"{operators_taking(ValueKind.ONE)}; null for {operators_taking(ValueKind.NONE)}."
            )
        ),
    ]
    #: The one-line reason for a skip; ``{value}`` becomes the Prospect's value for the field.
    reason: Annotated[
        str, Field(description="Why a row is skipped, in one short line; {value} is its value.")
    ]
    #: Whether a later list's row failing it withdraws its Business's waiting Draft.
    withdraws_queued_draft: Annotated[
        bool,
        Field(
            description="False for a rule about the contact rather than the business; else true."
        ),
    ] = True


@dataclass(frozen=True)
class SetupColumn:
    """One line of the column mapping: which column of the Prospect list holds a field."""

    #: The field's name, as the rules use it.
    field: Annotated[
        str, Field(description="The field's name, as the rules use it: lower case, with _.")
    ]
    #: The column's heading in the Prospect list.
    column: Annotated[
        str, Field(description="The column's heading, exactly as the business lists give it.")
    ]


@dataclass(frozen=True)
class SetupRules:
    """The Client's rules file, as a person edits it."""

    #: The column mapping, in file order. A field mapped twice fails the run's reader.
    columns: tuple[SetupColumn, ...]
    #: In file order, which is the order they run in.
    field_rules: Annotated[
        tuple[SetupFieldRule, ...], Field(description="In the order they run.")
    ] = ()
    #: Plain sentences the Decider applies, in file order.
    judgement_rules: Annotated[tuple[str, ...], Field(description="Each one plain sentence.")] = ()
    #: Names of Facts the Writer is never shown when it writes a first email, in file order.
    first_email_leaves_out: Annotated[
        tuple[str, ...],
        Field(
            description="Names of Facts no first email uses, exactly as the fact sheet names them."
        ),
    ] = ()
    #: What a reply may ask about that always goes to a person.
    handoff_topics: tuple[str, ...] = ()
    #: Words that make a reply a Stop without a model call.
    stop_keywords: tuple[str, ...] = ()
    #: Wording no Draft may use: a Draft that does fails its code check.
    promise_wording: tuple[str, ...] = ()

    @classmethod
    def of(cls, rules: Rules) -> SetupRules:
        """Rules as a run read them, as a person edits them."""
        return cls(
            columns=tuple(SetupColumn(field, column) for field, column in rules.columns.items()),
            field_rules=tuple(
                SetupFieldRule(
                    name=rule.name,
                    field=rule.field,
                    operator=rule.operator,
                    value=rule.value,
                    reason=rule.reason,
                    withdraws_queued_draft=rule.withdraws_queued_draft,
                )
                for rule in rules.field_rules
            ),
            judgement_rules=rules.judgement_rules,
            first_email_leaves_out=rules.first_email_leaves_out,
            handoff_topics=rules.handoff_topics,
            stop_keywords=rules.stop_keywords,
            promise_wording=rules.promise_wording,
        )


def read_rules(folder: Path) -> Rules:
    """The Client's rules file, as a run reads it. Raises ClientFolderError naming the file and
    the cause: it cannot be read as text, is not TOML, has an entry the file does not take, does
    not map a required field, or has a Field rule on a field it does not map, with an operator
    not in the fixed set, or with a value its operator does not take."""
    path = folder / RULES_FILE
    parsed = read_toml(_RulesFile, path)
    missing = [name for name in REQUIRED_FIELDS if name not in parsed.columns]
    if missing:
        raise ClientFolderError(path, f"[columns] must map {', '.join(missing)}")
    return Rules(
        columns=parsed.columns,
        field_rules=tuple(_field_rule(entry, parsed.columns, path) for entry in parsed.field_rules),
        judgement_rules=tuple(entry.rule for entry in parsed.judgement_rules),
        first_email_leaves_out=tuple(parsed.first_email.leave_out_facts),
        promise_wording=tuple(parsed.draft_checks.promise_wording),
        stop_keywords=tuple(parsed.stops.keywords),
        handoff_topics=tuple(parsed.handoffs.topics),
    )


def rules_file_text(client_name: str, rules: SetupRules) -> str:
    """The text of a rules file holding ``rules``, headed with the Client's name, with the
    comments that explain each part. Nothing is checked here: read it with :func:`read_rules` to
    check it."""
    blocks = [
        f"# {_possessive(client_name)} rules.",
        "\n".join(
            [
                _COLUMNS_NOTE,
                *(
                    f"{toml_key(mapped.field)} = {toml_string(mapped.column)}"
                    for mapped in rules.columns
                ),
            ]
        ),
        _FIELD_RULES_NOTE,
        *(_field_rule_text(rule) for rule in rules.field_rules),
        _JUDGEMENT_RULES_NOTE,
        *(f"[[judgement_rules]]\nrule = {toml_string(rule)}" for rule in rules.judgement_rules),
        f"{_FIRST_EMAIL_NOTE}\n{toml_list('leave_out_facts', rules.first_email_leaves_out)}",
        f"{_DRAFT_CHECKS_NOTE}\n{toml_list('promise_wording', rules.promise_wording)}",
        f"{_HANDOFFS_NOTE}\n{toml_list('topics', rules.handoff_topics)}",
        f"{_STOPS_NOTE}\n{toml_list('keywords', rules.stop_keywords)}",
    ]
    return "\n\n".join(blocks) + "\n"


# --- Reading ----------------------------------------------------------------------------------

type _Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class _FieldRuleEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str
    field: str
    operator: str
    value: str | list[str] | None = None
    reason: str
    withdraws_queued_draft: bool = True


class _JudgementRuleEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    rule: _Text


class _FirstEmailEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    leave_out_facts: list[_Text] = []


class _DraftChecksEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    promise_wording: list[_Text] = []


class _StopsEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    keywords: list[_Text] = []


class _HandoffsEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    topics: list[_Text] = []


class _RulesFile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    columns: dict[str, str]
    field_rules: list[_FieldRuleEntry] = []
    judgement_rules: list[_JudgementRuleEntry] = []
    first_email: _FirstEmailEntry = _FirstEmailEntry()
    draft_checks: _DraftChecksEntry = _DraftChecksEntry()
    stops: _StopsEntry = _StopsEntry()
    handoffs: _HandoffsEntry = _HandoffsEntry()


def _field_rule(entry: _FieldRuleEntry, columns: Mapping[str, str], path: Path) -> FieldRule:
    if entry.field not in columns:
        raise ClientFolderError(
            path,
            f"field rule {entry.name!r} uses field {entry.field!r}, which [columns] does not map",
        )
    try:
        check = build_check(entry.operator, entry.value)
    except ValueError as error:
        raise ClientFolderError(path, f"field rule {entry.name!r}: {error}") from None
    return FieldRule(
        name=entry.name,
        field=entry.field,
        check=check,
        reason=entry.reason,
        operator=Operator(entry.operator),
        value=entry.value,
        withdraws_queued_draft=entry.withdraws_queued_draft,
    )


# --- Writing ----------------------------------------------------------------------------------
# The file is written with the comments that explain it to a person editing it by hand, so a file
# saved from the dashboard reads the same as one made by hand, and a save changes only the lines
# the person changed.

_COLUMNS_NOTE = """\
# Which column of the Prospect list holds each field. The left side is the field name
# the rules below use; the right side is the column heading in prospects.csv.
# id, business and email are required. notes is optional and is never shown to the Writer.
[columns]"""

_FIELD_RULES_NOTE = """\
# Field rules. Each is checked against every new Prospect, in the order written here.
# The first one a Prospect fails decides its skip; every one it fails is recorded.
#
#   name      what the rule is called in decisions and reports
#   field     a field named in [columns] above
#   operator  one of: {operators}
#   value     a list for {lists} (ranges like "1000-1999",
#             both ends included); one value for {ones}; none for {nones}.
#             Text is compared ignoring case and surrounding space.
#   reason    the one-line reason for a skip; {{value}} becomes the Prospect's value for the field
#   withdraws_queued_draft
#             optional, true unless written. When a later list has a row for a Business with
#             a Draft waiting, and the row fails this rule, that Draft is withdrawn. Write
#             false for a rule about the contact rather than the Business itself, so another
#             contact at the same Business failing it withdraws nothing.""".format(
    operators=", ".join(f'"{operator}"' for operator in OPERATORS),
    lists=operators_taking(ValueKind.LIST),
    ones=operators_taking(ValueKind.ONE),
    nones=operators_taking(ValueKind.NONE),
)

_JUDGEMENT_RULES_NOTE = """\
# Judgement rules. Each is one plain sentence. The Decider is given every one, in this order,
# for each Prospect that passes the Field rules above, and names the one it applied.
# A rule that fits none of the Field rule operators goes here."""

_FIRST_EMAIL_NOTE = """\
# First emails. A first email is never written from the Facts named here: the Writer is not
# shown them, so a later change to one of them can't make a first email already sent wrong.
# Names as the Fact sheet gives them.
[first_email]"""

_DRAFT_CHECKS_NOTE = """\
# Draft checks. Code checks every Draft before the Reviewer sees it: it must name the Client,
# carry the unsubscribe line and ask for no customer's personal or credit details, and it must
# use none of the promise wording below. A Draft that fails goes to a person, not the queue.
# Each entry is a phrase, matched as whole words ignoring case and spacing, so "we guarantee"
# catches "We guarantee" but not "we never guarantee" or "we can't guarantee".
[draft_checks]"""

_HANDOFFS_NOTE = """\
# Hand-off topics. A reply asking about any of these always goes to a person as a Hand-off:
# it is never answered from the Fact sheet, even when the Fact sheet seems to cover it.
[handoffs]"""

_STOPS_NOTE = """\
# Stops. A reply holding any of these words or phrases is a Stop, caught in code before any
# model is asked: its Business is Suppressed for good and nothing is drafted in answer.
# Each is matched as whole words, ignoring case, in the sender's own words: never in text the
# reply quotes, such as this Client's unsubscribe line. The Decider still reads every other
# reply whole and catches a Stop in any other wording. Removing a keyword never lifts a Stop.
[stops]"""


def _field_rule_text(rule: SetupFieldRule) -> str:
    lines = [
        "[[field_rules]]",
        f"name = {toml_string(rule.name)}",
        f"field = {toml_string(rule.field)}",
        f"operator = {toml_string(rule.operator)}",
    ]
    if isinstance(rule.value, str):
        lines.append(f"value = {toml_string(rule.value)}")
    elif rule.value is not None:
        lines.append(toml_list("value", rule.value))
    lines.append(f"reason = {toml_string(rule.reason)}")
    if not rule.withdraws_queued_draft:
        lines.append("withdraws_queued_draft = false")
    return "\n".join(lines)


def _possessive(name: str) -> str:
    return f"{name}'" if name.endswith("s") else f"{name}'s"
