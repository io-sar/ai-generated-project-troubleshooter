"""Markdown escaping, shared by the app and the Markdown export so the rule lives once."""

import re

# Everything Streamlit's and common Markdown renderers treat as syntax, including
# Streamlit's :colour[] directives and $maths$.
_MARKDOWN_SYNTAX = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>~$:])")

# Renderers also turn bare web and email addresses into links, and a backslash doesn't stop
# them. An invisible character inside the address does, and the text still looks the same.
_ADDRESS_START = re.compile(r"https?:(?=//)|www(?=\.)|(?<=[-.\w+])@(?=[-\w]+\.)", re.IGNORECASE)
WORD_JOINER = "\u2060"


def escape_markdown(text: str) -> str:
    """Escape Markdown so text shows exactly as written, with no links, images or styling.

    Args:
        text: Text that may come from a model or a visitor.

    Returns:
        The text with every Markdown character backslash-escaped, and an invisible word
        joiner in each web or email address so it isn't turned into a link.
    """
    unlinked = _ADDRESS_START.sub(lambda match: match[0] + WORD_JOINER, text)
    return _MARKDOWN_SYNTAX.sub(r"\\\1", unlinked)
