"""A reply's own words: the Stop keyword check reads only what the sender wrote, never the text
their mail program quoted, such as the unsubscribe line of the Client's own email."""

import pytest

from outreach.rules import own_words

#: The Client's own email, as a mail program quotes it below a reply.
QUOTED_EMAIL = (
    "> Hello,\n"
    ">\n"
    "> I'm writing from Perfect Score, a credit repair business.\n"
    ">\n"
    '> If you would rather not hear from us, reply "remove me" and we will not contact you again.'
)


@pytest.mark.parametrize(
    ("message", "own"),
    [
        pytest.param(
            "Remove me from your list.", "Remove me from your list.", id="no quote: kept whole"
        ),
        pytest.param(
            "Thanks.\n\nCould someone call me Tuesday?\nRegards, Jo",
            "Thanks.\n\nCould someone call me Tuesday?\nRegards, Jo",
            id="no quote, several lines: kept as written",
        ),
        pytest.param(
            "Yes please, we want to hear more.\n\n"
            "On Mon, 21 Dec 2026 at 16:30, Perfect Score <hello@perfectscore.example> wrote:\n"
            f"{QUOTED_EMAIL}",
            "Yes please, we want to hear more.",
            id="top-posted, Gmail: the header and the quote go",
        ),
        pytest.param(
            "Sounds good.\n\n"
            "On Mon, 21 Dec 2026 at 16:30, Perfect Score <\n"
            "hello@perfectscore.example> wrote:\n\n"
            f"{QUOTED_EMAIL}",
            "Sounds good.",
            id="Gmail's header wrapped onto two lines",
        ),
        pytest.param(
            "On 21/12/2026 4:30 pm, Perfect Score wrote:\n"
            f"{QUOTED_EMAIL}\n\n"
            "We'd like to hear more. How do our customers book?",
            "We'd like to hear more. How do our customers book?",
            id="bottom-posted: the sender's words below the quote are kept",
        ),
        pytest.param(
            "> Would your customers benefit from a free review?\n"
            "Yes, a few of them would.\n"
            '> If you would rather not hear from us, reply "remove me".\n'
            "Remove me anyway, thanks.",
            "Yes, a few of them would.\nRemove me anyway, thanks.",
            id="interleaved: each quoted line goes, each own line stays",
        ),
        pytest.param(
            "Please take us off your list.\n\n"
            "________________________________\n"
            "From: Perfect Score <hello@perfectscore.example>\n"
            "Sent: Monday, 21 December 2026 4:30 PM\n"
            "To: Gold Coast Prestige Cars <sales@gcprestige.example>\n"
            "Subject: Helping your declined customers\n\n"
            "Hello,\n\n"
            'If you would rather not hear from us, reply "remove me".',
            "Please take us off your list.",
            id="Outlook: everything from its From/Sent header block goes",
        ),
        pytest.param(
            "Interested, tell me more.\n\n"
            "-----Original Message-----\n"
            "From: Perfect Score <hello@perfectscore.example>\n"
            'If you would rather not hear from us, reply "remove me".',
            "Interested, tell me more.",
            id="Outlook: everything from Original Message goes",
        ),
        pytest.param(
            'Interested.\n\n*From:* Perfect Score\n*Sent:* Monday\n\nreply "remove me"',
            "Interested.",
            id="Outlook's header block starred, as plain text sometimes gives it",
        ),
        pytest.param(
            "From: the practice manager\nWe would like to know more.",
            "From: the practice manager\nWe would like to know more.",
            id="a From: line with no Sent: under it is the sender's own",
        ),
        pytest.param(
            "On Tuesday we are free. Remove me after that, though.",
            "On Tuesday we are free. Remove me after that, though.",
            id="a line starting On that is no quote header is kept",
        ),
        pytest.param(
            "On Tuesday we are free.\n"
            "On Mon, 21 Dec 2026 at 16:30, Perfect Score wrote:\n"
            f"{QUOTED_EMAIL}",
            "On Tuesday we are free.",
            id="an own line starting On just above a quote header is kept",
        ),
        pytest.param(f"\n{QUOTED_EMAIL}\n", "", id="nothing but a quote: no own words"),
    ],
)
def test_a_replys_own_words_leave_out_only_the_text_it_quotes(message: str, own: str) -> None:
    assert own_words(message) == own


def test_quoted_lines_marked_with_space_before_the_marker_are_still_quoted() -> None:
    assert own_words("Call me.\n  > remove me\n\t>> remove me too") == "Call me."
