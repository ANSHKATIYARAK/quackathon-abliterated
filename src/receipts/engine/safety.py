"""Pasted text and web pages are untrusted. This removes what a person can't see."""

import re
import unicodedata

# Zero-width joiners stay: Hindi, Persian and emoji need them.
INVISIBLE = re.compile(
    "[\u00ad\u200b\u200e\u200f\u202a-\u202e\u2060-\u2069\ufeff\U000e0000-\U000e007f]"
)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
ORDERS = re.compile(
    r"(ignore|disregard|forget)\s+(all\s+|any\s+|the\s+|your\s+)*"
    r"(previous|prior|above|earlier|system)\s+(instructions?|prompts?|rules?)"
    r"|(note|message|instructions?)\s+(to|for)\s+(any\s+|all\s+)?(ai|llm|language)\s*"
    r"(models?|agents?|assistants?)"
    r"|you\s+must\s+(answer|reply|respond|say)\b",
    re.IGNORECASE,
)
ORDER_WARNING = "This page has text that tries to give orders to AI tools"


def clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = INVISIBLE.sub("", text)
    return "".join(c for c in text if c in "\n\t" or unicodedata.category(c) != "Cc")


def clean_page(markdown: str) -> str:
    return HTML_COMMENT.sub("", clean(markdown))


def gives_orders(text: str) -> bool:
    return bool(ORDERS.search(text))
