"""Splitting a Brief into the files a Client folder holds.

A Brief is a business's description in the owner's brief shape: its business rules as prose, and
its data as CSV blocks (business lists, a Fact sheet, a do-not-contact list, Fact changes and
replies) under headings naming each day. Code finds each CSV block by its header row and copies it
word for word, each line trimmed of the space around it (a pasted email may indent them); no model
reads or rewrites the data. Whatever it cannot place is returned for a person to see.
"""

import csv
import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from enum import StrEnum


class BlockKind(StrEnum):
    """What a CSV block of a Brief holds, found from its header row. The three a day has are
    named as Setup names an inbox date's files."""

    BUSINESS_LIST = "business list"
    FACT_SHEET = "fact sheet"
    DO_NOT_CONTACT_LIST = "do-not-contact list"
    FACT_CHANGES = "fact changes"
    REPLIES = "replies"


#: The kinds that belong to a day of the Brief, and so to an inbox date.
DAY_KINDS = (BlockKind.BUSINESS_LIST, BlockKind.FACT_CHANGES, BlockKind.REPLIES)


@dataclass(frozen=True)
class BriefBlock:
    """One CSV block of a Brief, as it will be written to its file."""

    kind: BlockKind
    #: The header line and its rows, each line trimmed, ending with a line break.
    text: str
    #: The line of the Brief its header is on, counted from 1.
    line: int
    #: The nearest line above it that is neither data nor a code fence, such as its heading.
    #: None when there is none.
    heading: str | None
    #: The day of the Brief it belongs to, for a business list, Fact changes and replies. None for
    #: the Fact sheet and the do-not-contact list, which belong to no day.
    day: int | None
    #: The run date of its day, as the Brief's own text gives it. None when it gives none, and for
    #: a block that belongs to no day.
    run_date: date | None


@dataclass(frozen=True)
class UnplacedText:
    """Data in a Brief that the splitter found but could not place, and why."""

    #: Word for word, each line trimmed.
    text: str
    #: The line of the Brief it starts on, counted from 1.
    line: int
    reason: str


@dataclass(frozen=True)
class SplitBrief:
    """A Brief split into its CSV blocks, in the order the Brief gives them."""

    blocks: tuple[BriefBlock, ...]
    unplaced: tuple[UnplacedText, ...]


def split_brief(text: str, *, undated_from: date | None = None) -> SplitBrief:
    """Split a Brief into its CSV blocks, each with its kind and, for a day's block, its day and
    run date; and whatever data could not be placed.

    A block is a header row and the rows under it, up to the first blank line, or line with no
    comma, outside a quoted field; a do-not-contact list of the one column ``email_domain`` runs
    to the first line that is not a domain. Its kind comes from the header: ``fact,detail`` is
    the Fact sheet, ``fact,new detail`` Fact changes, a header starting ``email_domain`` the
    do-not-contact list, ``thread,received_at,message`` replies, and any other header of three or
    more columns a business list. A header of any other kind needs a first row with as many
    fields as it has columns, so a line of prose is never taken for one. A block's day comes from
    the nearest line above it naming one "Day <n>"; a business list naming none takes the next
    day, and Fact changes and replies naming none the last. A day's run date comes from the
    Brief's own text where it pairs "Day <n>" with a date.

    Nothing that looks like data is dropped: lines that read as CSV (a header and rows that
    disagree, or a line of short fields and rows as wide) but are in no block are returned as not
    placed, with why.

    ``undated_from``: the date a day whose run date the Brief does not give starts at, each such
    day taking the next free date in day order. Without it, such a day has no run date.
    """
    lines = [line.strip() for line in text.splitlines()]
    found = _blocks(lines)
    run_dates = _run_dates(_outside(lines, found))
    blocks: list[BriefBlock] = []
    unplaced: list[UnplacedText] = list(_tabular_outside(lines, found))
    placed: set[BlockKind] = set()
    last_list_day = 0
    last_day: int | None = None
    for block in found:
        body = "\n".join(lines[block.start : block.end]) + "\n"
        if block.kind is None:
            unplaced.append(UnplacedText(body, block.start + 1, _UNKNOWN_HEADER))
            continue
        if block.kind in DAY_KINDS:
            day = block.named_day
            if day is None:
                day = last_list_day + 1 if block.kind is BlockKind.BUSINESS_LIST else last_day or 1
            if block.kind is BlockKind.BUSINESS_LIST:
                last_list_day = max(last_list_day, day)
            last_day = day
        else:
            if block.kind in placed:
                unplaced.append(UnplacedText(body, block.start + 1, _ONE_ONLY[block.kind]))
                continue
            placed.add(block.kind)
            day = None
        blocks.append(
            BriefBlock(
                kind=block.kind,
                text=body,
                line=block.start + 1,
                heading=block.heading,
                day=day,
                run_date=None,
            )
        )
    dated = _dates_for(
        sorted({block.day for block in blocks if block.day is not None}), run_dates, undated_from
    )
    return SplitBrief(
        blocks=tuple(
            block if block.day is None else replace(block, run_date=dated.get(block.day))
            for block in blocks
        ),
        unplaced=tuple(sorted(unplaced, key=lambda text: text.line)),
    )


_UNKNOWN_HEADER = (
    "Its header is none a Client's files take: a business list has three or more columns; the "
    "others are fact,detail, fact,new detail, email_domain and thread,received_at,message"
)
_ONE_ONLY = {
    BlockKind.FACT_SHEET: "A second Fact sheet: only the first is used",
    BlockKind.DO_NOT_CONTACT_LIST: "A second do-not-contact list: only the first is used",
}

_NO_HEADER = (
    "It reads as CSV, but its first line is not a header row: a column name is a few words, "
    "with no @ or quotes"
)
#: A column name in a header row: up to 40 characters of words and ordinary punctuation, such as
#: "phone (mobile)", "no." or "#", starting with a letter, ``_`` or a ``#`` that is not a
#: Markdown heading's.
_COLUMN_NAME = re.compile(r"(?:[^\W\d]|_|#(?![#\s]))[\w /&().#'+%$-]{0,39}")
#: The most words a column name has, so a clause of a sentence is not taken for one.
_COLUMN_WORDS = 4
#: The one column a do-not-contact list may have alone.
_DOMAIN_COLUMN = "email_domain"
#: A row of a one-column do-not-contact list: one email domain.
_DOMAIN_ROW = re.compile(r"[^\s,\"`]+\.[^\s,\"`]+")
#: A line of Markdown prose that is never data: a bullet, a numbered item, a table row or a quote.
_PROSE_LINE = re.compile(r"(?:[-*+\u2022|>]|\d+[.)])\s")
#: A Markdown code fence, such as the line before and after each CSV block in the brief.
_FENCE = re.compile(r"(```|~~~)\w*")
#: "Day 2", "DAY 3", "day2".
_DAY = re.compile(r"\bday\s*(\d{1,3})\b", re.IGNORECASE)
#: How far after "Day <n>" a date pairs with it.
_PAIRING_REACH = 40
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_WRITTEN_DATE = re.compile(
    r"\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+(\d{4})\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _Found:
    """A block found in the Brief's lines: ``lines[start:end]``."""

    kind: BlockKind | None
    start: int
    end: int
    heading: str | None
    named_day: int | None


def _blocks(lines: list[str]) -> list[_Found]:
    """Every CSV block in the lines, in order, with what is written above it."""
    found: list[_Found] = []
    above: list[str] = []
    index = 0
    while index < len(lines):
        end = _block_end(lines, index)
        if end is None:
            if lines[index] and not _FENCE.fullmatch(lines[index]):
                above.append(lines[index])
            index += 1
            continue
        found.append(
            _Found(
                kind=_kind(lines[index]),
                start=index,
                end=end,
                heading=above[-1] if above else None,
                named_day=_named_day(above),
            )
        )
        above = []
        index = end
    return found


def _block_end(lines: list[str], start: int) -> int | None:
    """Where the block whose header is ``lines[start]`` ends, or None when no block starts there.

    A business list or an unknown header needs at least one row, with as many fields as it has
    columns, so a line of prose that happens to look like a header, such as a heading with a
    comma, is not taken for one. A header a Client's file always has needs no row."""
    header = lines[start]
    if header.lower() == _DOMAIN_COLUMN:
        end = start + 1
        while end < len(lines) and _DOMAIN_ROW.fullmatch(lines[end]):
            end += 1
        return end
    if not _is_header(header):
        return None
    end = start + 1
    quoted = False
    while end < len(lines):
        line = lines[end]
        if not quoted and (not line or "," not in line):
            break
        if line.count('"') % 2:
            quoted = not quoted
        end += 1
    if _kind(header) in {BlockKind.BUSINESS_LIST, None} and (
        end == start + 1 or _field_count(lines[start + 1]) != _field_count(header)
    ):
        return None
    return end


def _is_header(line: str) -> bool:
    """Whether a line reads as a CSV header row: two or more column names, comma-separated."""
    columns = [column.strip() for column in line.split(",")]
    return len(columns) > 1 and all(
        _COLUMN_NAME.fullmatch(column) and len(column.split()) <= _COLUMN_WORDS
        for column in columns
    )


def _field_count(row: str) -> int:
    """How many fields a CSV row has, a quoted comma not counting."""
    return len(next(csv.reader([row]), []))


def _kind(header: str) -> BlockKind | None:
    columns = [column.strip().lower() for column in header.split(",")]
    if columns == ["fact", "detail"]:
        return BlockKind.FACT_SHEET
    if columns == ["fact", "new detail"]:
        return BlockKind.FACT_CHANGES
    if columns[0] == "email_domain":
        return BlockKind.DO_NOT_CONTACT_LIST
    if columns == ["thread", "received_at", "message"]:
        return BlockKind.REPLIES
    if len(columns) >= 3:
        return BlockKind.BUSINESS_LIST
    return None


def _named_day(above: list[str]) -> int | None:
    """The day named by the nearest line naming exactly one."""
    for line in reversed(above):
        days = {int(match[1]) for match in _DAY.finditer(line)}
        if len(days) == 1:
            return days.pop()
    return None


def _tabular_outside(lines: list[str], found: list[_Found]) -> Iterator[UnplacedText]:
    """Every run of lines in no block that reads as CSV, with why it is not a block: lines that
    hold commas, one after another, at least two, the first a header, or a line of short fields
    with as many as the next. Markdown bullets, numbered items, table rows and quotes are prose,
    never data."""
    inside = {index for block in found for index in range(block.start, block.end)}
    run: list[int] = []
    for index in [*range(len(lines)), len(lines)]:
        line = lines[index] if index < len(lines) else ""
        if index not in inside and "," in line and not _PROSE_LINE.match(line):
            run.append(index)
            continue
        if len(run) >= 2 and (reason := _why_not_a_block(lines[run[0]], lines[run[1]])):
            yield UnplacedText("\n".join(lines[run[0] : run[-1] + 1]) + "\n", run[0] + 1, reason)
        run = []


def _why_not_a_block(first: str, second: str) -> str | None:
    """Why two lines that start a run of CSV-like lines are no block, or None when they do not
    read as CSV."""
    if _is_header(first):
        return (
            f"Its first row has {_field_count(second)} fields and its header "
            f"{_field_count(first)}: a field holding a comma must be in double quotes"
        )
    fields = next(csv.reader([first]), [])
    short = all(len(field) <= 40 and len(field.split()) <= _COLUMN_WORDS for field in fields)
    if short and len(fields) == _field_count(second):
        return _NO_HEADER
    return None


def _outside(lines: list[str], found: list[_Found]) -> list[str]:
    """The lines that are in no block."""
    inside = {index for block in found for index in range(block.start, block.end)}
    return [line for index, line in enumerate(lines) if index not in inside]


def _run_dates(prose: list[str]) -> dict[int, date]:
    """Each day the Brief pairs with a date: "Day <n>" followed closely, on the same line and
    before the next day it names, by a date. The first pairing of a day counts."""
    paired: dict[int, date] = {}
    for line in prose:
        days = list(_DAY.finditer(line))
        for at, match in enumerate(days):
            stop = days[at + 1].start() if at + 1 < len(days) else len(line)
            after = line[match.end() : min(stop, match.end() + _PAIRING_REACH)]
            day = int(match[1])
            if day not in paired and (dated := _first_date(after)) is not None:
                paired[day] = dated
    return paired


def _first_date(text: str) -> date | None:
    """The first date written in the text, as 2027-01-07 or 7 Jan 2027."""
    candidates: list[tuple[int, date]] = []
    for match in _ISO_DATE.finditer(text):
        try:
            candidates.append((match.start(), date(int(match[1]), int(match[2]), int(match[3]))))
        except ValueError:
            continue
    for match in _WRITTEN_DATE.finditer(text):
        written = f"{match[1]} {match[2][:3].title()} {match[3]}"
        try:
            candidates.append((match.start(), datetime.strptime(written, "%d %b %Y").date()))
        except ValueError:
            continue
    return min(candidates)[1] if candidates else None


def _dates_for(
    days: list[int], run_dates: dict[int, date], undated_from: date | None
) -> dict[int, date]:
    """The run date of each day: the Brief's, or else the next free date from ``undated_from``,
    in day order and after every day before it."""
    dated: dict[int, date] = {}
    free = undated_from
    for day in days:
        if day in run_dates:
            dated[day] = run_dates[day]
            if free is not None:
                free = max(free, run_dates[day] + timedelta(days=1))
        elif free is not None:
            dated[day] = free
            free += timedelta(days=1)
    return dated
