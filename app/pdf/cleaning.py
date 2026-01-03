"""Remove the formatting marks the layout model writes into the text."""

import re

# Text the layout model found inside a diagram, wrapped in HTML comments. It is
# read in rows straight across the whole diagram, so it comes out as noise.
PICTURE_TEXT = re.compile(
    r"<!-- Start of picture text -->.*?<!-- End of picture text -->",
    re.DOTALL,  # let . match newlines too: the diagram text spans many lines
)
# An invisible "soft hyphen" (U+00AD) marks where a word was split across lines:
# "exam-" + "ple". Remove it and the space after it, joining the word again.
SOFT_HYPHEN = re.compile(r"\u00ad\s+")
SUPERSCRIPT = re.compile(r"<sup>.*?</sup>")  # author and footnote markers: Gao<sup>a</sup>
STYLE_TAGS = re.compile(r"</?(u|mark)>")  # <u>underlined</u>, <mark>highlighted</mark>
LINE_BREAK = re.compile(r"<br\s*/?>")  # line breaks inside table cells
BOLD = re.compile(r"\*\*(.+?)\*\*")  # **text** -> text
ITALIC = re.compile(r"(?<!\w)_(.+?)_(?!\w)")  # _text_ -> text, leaves snake_case alone
QUOTE_MARKER = re.compile(r"^>\s?", re.MULTILINE)  # "> " before affiliations and footnotes
TRAILING_SPACES = re.compile(r"[ \t]+$", re.MULTILINE)
EXTRA_BLANK_LINES = re.compile(r"\n{3,}")


def strip_markup(text: str) -> str:
    """Remove Markdown and HTML marks, keeping the words. Headings keep their #.

    Order matters in two places. Superscripts go before bold, because a "**"
    footnote marker (Rao<sup>**</sup>) would pair with the next bold marker.
    The whitespace rules go last, because removing marks leaves trailing
    spaces and empty lines behind.
    """
    text = PICTURE_TEXT.sub("", text)
    text = SOFT_HYPHEN.sub("", text)
    text = SUPERSCRIPT.sub("", text)
    text = STYLE_TAGS.sub("", text)
    text = LINE_BREAK.sub(" ", text)
    text = BOLD.sub(r"\1", text)
    text = ITALIC.sub(r"\1", text)
    text = QUOTE_MARKER.sub("", text)
    text = TRAILING_SPACES.sub("", text)
    text = EXTRA_BLANK_LINES.sub("\n\n", text)
    return text.strip()