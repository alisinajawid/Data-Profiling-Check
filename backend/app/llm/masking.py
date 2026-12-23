"""Keeping personal data out of prompts.

The thesis rule: raw rows are never sent to a provider, only summaries and masked
examples. `shape_of` turns a value into its pattern ('Bishkek' -> 'Aaaaaaa',
'2026-01-05' -> '9999-99-99'), enough to show a format without showing the data.
`mask_text` redacts obvious personal data inside free text (messages, column names).
"""

import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"https?://\S+", re.IGNORECASE)
PHONE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{6,}\d(?!\w)")
LONG_NUMBER = re.compile(r"\d{9,}")


def shape_of(value: str, max_length: int = 40) -> str:
    """Letters become a/A, digits 9, everything else stays: the format without the content."""
    out = []
    for char in value[:max_length]:
        if char.isdigit():
            out.append("9")
        elif char.isalpha():
            out.append("A" if char.isupper() else "a")
        else:
            out.append(char)
    return "".join(out) + ("…" if len(value) > max_length else "")


def mask_text(text: str) -> str:
    """Replace emails, URLs, phone numbers and long digit runs with placeholders."""
    text = EMAIL.sub("<email>", text)
    text = URL.sub("<url>", text)
    text = LONG_NUMBER.sub("<number>", text)  # unbroken digit runs: card, account, id numbers
    return PHONE.sub("<phone>", text)
