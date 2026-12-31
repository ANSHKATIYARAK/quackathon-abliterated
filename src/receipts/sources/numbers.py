"""Number parsing and precision-aware comparison for official sources."""

from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation

_SCALES: dict[str, Decimal] = {
    "k": Decimal("1e3"),
    "thousand": Decimal("1e3"),
    "m": Decimal("1e6"),
    "mn": Decimal("1e6"),
    "million": Decimal("1e6"),
    "b": Decimal("1e9"),
    "bn": Decimal("1e9"),
    "billion": Decimal("1e9"),
    "t": Decimal("1e12"),
    "tn": Decimal("1e12"),
    "trillion": Decimal("1e12"),
}

_NUMBER_RE = re.compile(
    r"""
    ^\s*
    (?:(?:about|around|roughly|approximately|approx\.?|nearly|almost)\s+)?
    (?:[~≈]\s*)?
    (?P<sign1>[+-])?\s*
    (?:(?:US\$|\$|€|£|₹|¥|(?:USD|EUR|GBP|INR|JPY)\s+))?
    (?P<sign2>[+-])?\s*
    (?P<mantissa>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)
    (?:\s*(?P<scale>trillion|billion|million|thousand|tn|bn|mn|[kmbt]))?
    (?:\s*(?P<percent>%|percent))?
    \s*$
    """,
    re.IGNORECASE | re.VERBOSE,
)

# "over 100,000", "at least 5 million", "under 80", "100k+"
_LIMIT_RE = re.compile(
    r"""^\s*(?:
    (?P<over>over|above|more\s+than|greater\s+than|>(?!=))
    |(?P<least>at\s+least|>=|≥)
    |(?P<under>under|below|less\s+than|fewer\s+than|<(?!=))
    |(?P<most>at\s+most|<=|≤)
    )\s*(?P<number>.+)$""",
    re.IGNORECASE | re.VERBOSE,
)

_LIVE_TOLERANCE = Decimal("0.02")


def _parse_claimed(claimed: str) -> tuple[Decimal, Decimal, int]:
    """Return (signed_mantissa, scale, decimal_places) or raise ValueError."""
    if not isinstance(claimed, str) or not claimed.strip():
        raise ValueError(f"Cannot parse empty or non-string number: {claimed!r}")

    match = _NUMBER_RE.match(claimed)
    if not match:
        raise ValueError(f"Cannot parse number from {claimed!r}")

    sign1, sign2 = match.group("sign1"), match.group("sign2")
    if sign1 and sign2:
        raise ValueError(f"Multiple signs in number: {claimed!r}")
    sign = sign1 or sign2 or ""

    raw_mantissa = match.group("mantissa").replace(",", "")
    if "." in raw_mantissa:
        decimals = len(raw_mantissa.split(".", 1)[1])
    else:
        decimals = 0

    try:
        mantissa = Decimal(f"{sign}{raw_mantissa}")
    except InvalidOperation as exc:
        raise ValueError(f"Invalid numeric value: {claimed!r}") from exc

    scale_word = match.group("scale")
    scale = _SCALES[scale_word.lower()] if scale_word else Decimal(1)
    return mantissa, scale, decimals


def _limit(claimed: str) -> tuple[str | None, str]:
    """Split "over 100,000" into ("over", "100,000"). Plain numbers have no limit."""
    if not isinstance(claimed, str):
        return None, claimed
    if match := _LIMIT_RE.match(claimed):
        kind = next(k for k in ("over", "least", "under", "most") if match[k])
        return kind, match["number"]
    if claimed.rstrip().endswith("+"):
        return "least", claimed.rstrip()[:-1]
    return None, claimed


def same_number(claimed: str, actual: float, live: bool = False, slack: float = 0) -> bool:
    """Return True if `actual` matches `claimed` at the claim's precision (or within 2% if live).

    `slack` allows an extra difference, in the same unit as `actual`.
    For "over 100,000" or "at least 5 million", return True if `actual` is on that side."""
    limit, claimed = _limit(claimed)
    mantissa, scale, decimals = _parse_claimed(claimed)

    if isinstance(actual, bool) or not isinstance(actual, (int, float, Decimal)):
        return False
    if isinstance(actual, float) and (math.isnan(actual) or math.isinf(actual)):
        return False

    try:
        actual_dec = actual if isinstance(actual, Decimal) else Decimal(str(actual))
    except InvalidOperation:
        return False
    if actual_dec.is_nan() or actual_dec.is_infinite():
        return False

    if limit:
        number = mantissa * scale
        within = {
            "over": actual_dec > number,
            "least": actual_dec >= number,
            "under": actual_dec < number,
            "most": actual_dec <= number,
        }[limit]
        margin = max(Decimal(str(slack)), _LIVE_TOLERANCE * abs(actual_dec) if live else 0)
        if not within and margin and abs(actual_dec - number) <= margin:
            raise ValueError(f"{actual} is too close to call for a changing number")
        return within

    scaled_actual = actual_dec / scale
    half_step = Decimal("0.5") * (Decimal(10) ** -decimals)
    if abs(scaled_actual - mantissa) <= half_step:
        return True

    if slack and abs(actual_dec - mantissa * scale) <= Decimal(str(slack)):
        return True

    if live and actual_dec != 0:
        claimed_val = mantissa * scale
        if abs(actual_dec - claimed_val) <= _LIVE_TOLERANCE * abs(actual_dec):
            return True

    return False
