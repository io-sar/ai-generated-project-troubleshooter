import pytest

from troubleshooter.export.markdown import WORD_JOINER
from troubleshooter.export.markdown import escape_markdown as plain


@pytest.mark.parametrize(
    ("text", "escaped"),
    [
        ("[click](http://evil.example)", r"\[click\]\(http\:" + WORD_JOINER + r"//evil\.example\)"),
        (
            "![](http://evil.example/t.png)",
            r"\!\[\]\(http\:" + WORD_JOINER + r"//evil\.example/t\.png\)",
        ),
        ("<script>alert(1)</script>", r"\<script\>alert\(1\)\</script\>"),
        ("**bold** _it_ `code`", r"\*\*bold\*\* \_it\_ \`code\`"),
        (":red[alarm] $x$", r"\:red\[alarm\] \$x\$"),
        ("# heading", r"\# heading"),
        ("back\\slash", "back\\\\slash"),
    ],
)
def test_escapes_markdown_syntax(text: str, escaped: str) -> None:
    assert plain(text) == escaped


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("see http://evil.example/a", "see http:|//evil.example/a"),
        ("HTTPS://evil.example", "HTTPS:|//evil.example"),
        ("www.evil.example", "www|.evil.example"),
        ("me@evil.example", "me@|evil.example"),
    ],
)
def test_addresses_are_broken_up_so_they_are_not_linked(text: str, shown: str) -> None:
    unescaped = plain(text).replace("\\", "")

    assert unescaped == shown.replace("|", WORD_JOINER)


@pytest.mark.parametrize("text", ["ratio 3:1", "R&D @ 9am", "@handle", "and/or"])
def test_text_that_only_resembles_an_address_gets_no_joiner(text: str) -> None:
    assert WORD_JOINER not in plain(text)


def test_plain_words_are_unchanged() -> None:
    assert plain("Two milestones slipped this month") == "Two milestones slipped this month"


def test_empty_text_stays_empty() -> None:
    assert plain("") == ""
