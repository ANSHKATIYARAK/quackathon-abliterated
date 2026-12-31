"""OpenAlex scholarly paper source."""

from __future__ import annotations

import re
from typing import Any

from receipts.contracts import Call, CallResult, Claim, Evidence
from receipts.sources.numbers import same_number
from receipts.sources.text import fold

SOURCE = "OpenAlex"
DEFAULT_URL = "https://openalex.org"
RETRACTION_WARNING = "This paper was retracted"

_DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.IGNORECASE)
_RETRACTED_PREFIX_RE = re.compile(r"^retracted(?:\s+article)?\s*:\s*", re.IGNORECASE)
_NEGATION_RE = re.compile(
    r"\b(?:not|never|didn'?t|did\s+not|doesn'?t|does\s+not|isn'?t|is\s+not|wasn'?t|was\s+not|weren'?t|were\s+not|no\s+longer)\b",
    re.IGNORECASE,
)


def _is_negated(claim: Claim) -> bool:
    if claim.facts.get("negated"):
        return False  # the engine already turns the answer around for these
    text = claim.text
    for key in ("title", "author", "doi"):
        val = (claim.facts.get(key) or "").strip()
        if val:
            text = re.sub(re.escape(val), "", text, flags=re.IGNORECASE)
    return bool(_NEGATION_RE.search(text))


_VENUE_ALIASES: dict[str, set[str]] = {
    "neurips": {
        "neural information processing systems",
        "advances in neural information processing systems",
    },
    "nips": {
        "neural information processing systems",
        "advances in neural information processing systems",
    },
    "icassp": {"ieee international conference on acoustics speech and signal processing"},
    "aaai": {"proceedings of the aaai conference on artificial intelligence"},
    "icml": {"international conference on machine learning"},
    "iclr": {"international conference on learning representations"},
    "cvpr": {"ieee cvf conference on computer vision and pattern recognition"},
}


# "neurips" and "neural information processing systems" both become "neurips".
_VENUE_KEYS = {
    re.sub(r"^(proceedings of the |advances in )", "", name): alias
    for alias, names in _VENUE_ALIASES.items()
    for name in names
} | {"nips": "neurips", "neural information processing systems": "neurips"}


def _normalize_doi(doi: str) -> str:
    cleaned = _DOI_PREFIX_RE.sub("", doi.strip()).strip()
    return f"https://doi.org/{cleaned}" if cleaned else ""


def _normalize_title(title: str) -> str:
    return fold(_RETRACTED_PREFIX_RE.sub("", title.strip()))


def _same_title(claimed: str, actual: str) -> bool:
    """Equal, or equal once a subtitle is left out."""
    if _normalize_title(claimed) == _normalize_title(actual):
        return True
    main_claimed, main_actual = claimed.split(":")[0], actual.split(":")[0]
    if (":" in claimed) == (":" in actual) or len(fold(main_claimed).split()) < 3:
        return False
    return _normalize_title(main_claimed) == _normalize_title(main_actual)


def _parse_bool(value: str) -> bool | None:
    low = value.strip().lower()
    if low in {"true", "yes", "1"}:
        return True
    if low in {"false", "no", "0"}:
        return False
    return None


def plan(claim: Claim) -> list[Call]:
    doi = _normalize_doi(claim.facts.get("doi") or "")
    if doi:
        return [Call(route_id="openalex:get:/works/{id}", path_params={"id": doi})]
    title = (claim.facts.get("title") or "").strip()
    if title:
        return [Call(route_id="openalex:get:/works", query={"search": title, "per-page": 5})]
    return []


def _unclear(
    why: str,
    url: str = DEFAULT_URL,
    quote: str = "",
    source_date: str | None = None,
    warnings: list[str] | None = None,
) -> list[Evidence]:
    return [
        Evidence(
            source=SOURCE,
            url=url,
            quote=quote,
            stance="unclear",
            why=why,
            source_date=source_date,
            warnings=warnings or [],
        )
    ]


def _work_url(work: dict[str, Any]) -> str:
    doi = work.get("doi")
    if isinstance(doi, str) and doi:
        return doi
    primary = work.get("primary_location")
    if isinstance(primary, dict):
        landing = primary.get("landing_page_url")
        if isinstance(landing, str) and landing:
            return landing
    work_id = work.get("id")
    if isinstance(work_id, str) and work_id:
        return work_id
    return DEFAULT_URL


def _extract_authors(work: dict[str, Any]) -> list[str]:
    authorships = work.get("authorships")
    if not isinstance(authorships, list):
        return []
    names: list[str] = []
    for entry in authorships:
        if not isinstance(entry, dict):
            continue
        author = entry.get("author")
        name = author.get("display_name") if isinstance(author, dict) else None
        if not isinstance(name, str) or not name.strip():
            raw = entry.get("raw_author_name")
            name = raw if isinstance(raw, str) else None
        if name and name.strip():
            names.append(name.strip())
    return names


def _name_words(name: str) -> list[str]:
    """ "LeCun, Y." -> ["y", "lecun"]"""
    last, comma, first = name.partition(",")
    return fold(f"{first} {last}" if comma else name).split()


def _same_person(claimed: list[str], actual: list[str]) -> bool:
    """Every claimed word is in the real name, or is an initial of it (either way round)."""
    left, whole_word = list(actual), False
    for word in claimed:
        if word in left:
            left.remove(word)
            whole_word = whole_word or len(word) > 1
            continue
        initial = next(
            (w for w in left if w[0] == word[0] and 1 in (len(w), len(word))),
            None,
        )
        if initial is None:
            return False
        left.remove(initial)
    return whole_word


def _find_author(claimed: str, authors: list[str]) -> tuple[str | None, bool]:
    """(the matching author, whether we're sure there is none)."""
    words = _name_words(re.sub(r"\bet\.? al\b\.?", "", claimed, flags=re.IGNORECASE))
    if not words:
        return None, False
    for author in authors:
        if _same_person(words, _name_words(author)):
            return author, False
    # "Geoff Hinton" or "Le Cun" could still be one of them, so only a new surname is certain.
    joined = "".join(words)
    for author in authors:
        surname = _name_words(author)[-1:]
        if surname and (surname[0] in words or surname[0] in joined):
            return None, False
    return None, any(re.fullmatch(r"[a-z]{2,}", word) for word in words)


def _venue_key(venue: str) -> str:
    key = fold(re.sub(r"\([^)]*\)", " ", venue))
    key = re.sub(r"^(the |proceedings of |advances in |annual |\d+(st|nd|rd|th)? )+", "", key)
    key = re.sub(r"( \d+)+$", "", key)
    return _VENUE_KEYS.get(key, key)


def _venues(work: dict[str, Any]) -> list[tuple[str, bool]]:
    """Every place this work appeared, main one first, and whether it is only a repository."""
    locations = work.get("locations")
    found = []
    for place in [
        work.get("primary_location"),
        *(locations if isinstance(locations, list) else []),
    ]:
        if not isinstance(place, dict):
            continue
        source = place.get("source") if isinstance(place.get("source"), dict) else {}
        name = source.get("display_name") or place.get("raw_source_name")
        if isinstance(name, str) and name.strip():
            repository = source.get("type") == "repository" or fold(name).startswith("arxiv")
            found.append((name, repository))
    return found


def _find_works(claim: Claim, result: CallResult) -> list[dict[str, Any]]:
    """The work behind a DOI, or every search hit with the claimed title."""
    body = result.body
    if not isinstance(body, dict):
        return []
    if result.call.route_id == "openalex:get:/works/{id}":
        return [body] if (body.get("id") or body.get("title") or body.get("display_name")) else []

    results = body.get("results")
    wanted = claim.facts.get("title") or ""
    if not isinstance(results, list) or not _normalize_title(wanted):
        return []
    matches = [w for w in results if isinstance(w, dict) and _same_title(wanted, _title(w))]
    claimed_author = (claim.facts.get("author") or "").strip()
    if claimed_author and claim.facts.get("field") != "author":
        matches = [
            w for w in matches if _find_author(claimed_author, _extract_authors(w))[0]
        ] or matches
    return matches


def _title(work: dict[str, Any]) -> str:
    title = work.get("title") or work.get("display_name")
    return title if isinstance(title, str) else ""


def _cited_by(work: dict[str, Any]) -> int:
    count = work.get("cited_by_count")
    return count if isinstance(count, int) else 0


def _agree(options: list[tuple[dict[str, Any], list[Evidence]]]) -> list[Evidence]:
    """Several papers share this title. Answer only if it doesn't matter which one is meant."""
    options.sort(key=lambda option: -_cited_by(option[0]))
    best = options[0][1]
    if len({evidence[0].stance for _, evidence in options}) == 1:
        return best
    famous = _cited_by(options[0][0]) >= 10 * max(1, _cited_by(options[1][0]))
    if famous and best[0].stance == "supports":
        return best
    return _unclear(
        f"{len(options)} papers share this title and give different answers.",
        url=best[0].url,
        quote=best[0].quote,
    )


def read(claim: Claim, results: list[CallResult]) -> list[Evidence]:
    field = (claim.facts.get("field") or "").strip()
    value = (claim.facts.get("value") or "").strip()
    if not field:
        return _unclear("Paper claim is missing the field to check.")
    if field in {"year", "author", "venue", "cited_by"} and _is_negated(claim):
        return _unclear("This claim is negated, so we can't settle it from a direct field match.")
    if not results:
        return _unclear("No OpenAlex response was received.")

    result = results[0]
    if result.status == 429:
        return _unclear("OpenAlex rate-limited this request (HTTP 429).")

    if result.status == 404 and result.call.route_id == "openalex:get:/works/{id}":
        doi_url = result.call.path_params.get("id") or DEFAULT_URL
        raw_msg = ""
        if isinstance(result.body, dict):
            raw_msg = str(result.body.get("message") or result.body.get("error") or "")
        if field == "exists":
            claimed_exists = _parse_bool(value) if value else True
            if "openalex" not in claim.text.lower():
                claimed_exists = None  # missing from OpenAlex doesn't mean it isn't real
            if claimed_exists is False:
                return [
                    Evidence(
                        source=SOURCE,
                        url=doi_url,
                        quote=raw_msg,
                        stance="supports",
                        why="This DOI was not found in OpenAlex.",
                    )
                ]
            if claimed_exists is True:
                return [
                    Evidence(
                        source=SOURCE,
                        url=doi_url,
                        quote=raw_msg,
                        stance="contradicts",
                        why="This DOI was not found in OpenAlex.",
                    )
                ]
        return _unclear("This DOI was not found in OpenAlex.", url=doi_url, quote=raw_msg)

    if not result.ok:
        status_note = f"HTTP {result.status}" if result.status is not None else "a request error"
        return _unclear(f"OpenAlex could not be reached ({status_note}).")

    works = _find_works(claim, result)
    if not works:
        return _unclear("No matching paper title was found in OpenAlex.")

    by_doi = result.call.route_id == "openalex:get:/works/{id}"
    title = (claim.facts.get("title") or "").strip()
    if by_doi and title and not _same_title(title, _title(works[0])):
        return _unclear(
            f'This DOI belongs to a paper with another title: "{_title(works[0])}".',
            url=_work_url(works[0]),
            quote=_title(works[0]),
            warnings=["The DOI and the title in this claim don't match"],
        )
    answers = [(work, _read_work(claim, work, field, value, by_doi)) for work in works]
    return _agree(answers) if len(answers) > 1 else answers[0][1]


def _read_work(
    claim: Claim, work: dict[str, Any], field: str, value: str, by_doi: bool
) -> list[Evidence]:
    url = _work_url(work)
    pub_date = work.get("publication_date")
    source_date = pub_date if isinstance(pub_date, str) and pub_date else None
    warnings = [RETRACTION_WARNING] if work.get("is_retracted") is True else []

    if field == "exists":
        title = str(work.get("title") or work.get("display_name") or "")
        claimed_exists = _parse_bool(value) if value else True
        if claimed_exists is None:
            return _unclear(
                f"Could not interpret exists value {value!r}.",
                url=url,
                quote=f"title: {title}",
                source_date=source_date,
                warnings=warnings,
            )
        stance = "supports" if claimed_exists else "contradicts"
        why = (
            "OpenAlex lists this paper."
            if claimed_exists
            else "OpenAlex lists this paper, contradicting the claim that it does not exist."
        )
        return [
            Evidence(
                source=SOURCE,
                url=url,
                quote=f"title: {title}",
                stance=stance,
                why=why,
                source_date=source_date,
                warnings=warnings,
            )
        ]

    if field == "year":
        if not value:
            return _unclear(
                "Paper claim is missing the claimed year.",
                url=url,
                source_date=source_date,
                warnings=warnings,
            )
        pub_year = work.get("publication_year")
        if isinstance(pub_year, bool) or not isinstance(pub_year, int):
            return _unclear(
                "OpenAlex does not list a publication year for this paper.",
                url=url,
                source_date=source_date,
                warnings=warnings,
            )
        quote = f"publication_year: {pub_year}"
        try:
            matches = same_number(value, float(pub_year))
        except ValueError:
            return _unclear(
                f"Could not compare claimed year {value!r}.",
                url=url,
                quote=quote,
                source_date=source_date,
                warnings=warnings,
            )
        if not matches and not by_doi and same_number(value, float(pub_year), slack=1):
            return _unclear(
                f"OpenAlex gives {pub_year}. Preprints and final versions often differ by a year.",
                url=url,
                quote=quote,
                source_date=source_date,
                warnings=warnings,
            )
        stance = "supports" if matches else "contradicts"
        why = (
            f"OpenAlex gives {pub_year} as the publication year."
            if matches
            else f"OpenAlex gives {pub_year} as the publication year, not {value}."
        )
        return [
            Evidence(
                source=SOURCE,
                url=url,
                quote=quote,
                stance=stance,
                why=why,
                source_date=source_date,
                warnings=warnings,
            )
        ]

    if field == "author":
        claimed_author = value or (claim.facts.get("author") or "").strip()
        if not claimed_author:
            return _unclear(
                "Paper claim is missing the author name.",
                url=url,
                source_date=source_date,
                warnings=warnings,
            )
        authors = _extract_authors(work)
        if not authors:
            return _unclear(
                "OpenAlex lists no authors for this paper.",
                url=url,
                source_date=source_date,
                warnings=warnings,
            )
        people = [p for p in re.split(r"\s+and\s+|\s*[&;]\s*", claimed_author) if p.strip()]
        found = [_find_author(person, authors) for person in people]
        names = [name for name, _ in found if name]
        if people and len(names) == len(people):
            return [
                Evidence(
                    source=SOURCE,
                    url=url,
                    quote=", ".join(dict.fromkeys(names)),
                    stance="supports",
                    why=f"OpenAlex lists {' and '.join(dict.fromkeys(names))} as an author.",
                    source_date=source_date,
                    warnings=warnings,
                )
            ]
        if work.get("is_authors_truncated") or not any(certain for _, certain in found):
            return _unclear(
                f"We couldn't tell whether {claimed_author} is one of the authors.",
                url=url,
                quote=", ".join(authors),
                source_date=source_date,
                warnings=warnings,
            )
        author_list = ", ".join(authors)
        return [
            Evidence(
                source=SOURCE,
                url=url,
                quote=author_list,
                stance="contradicts",
                why=f"OpenAlex does not list {claimed_author} among the paper's authors.",
                source_date=source_date,
                warnings=warnings,
            )
        ]

    if field == "venue":
        if not value:
            return _unclear(
                "Paper claim is missing the claimed venue.",
                url=url,
                source_date=source_date,
                warnings=warnings,
            )
        venues = _venues(work)
        if not venues:
            return _unclear(
                "OpenAlex does not list a publication venue for this paper.",
                url=url,
                source_date=source_date,
                warnings=warnings,
            )
        wanted = _venue_key(value)
        venue = next((name for name, _ in venues if _venue_key(name) == wanted), None)
        matches = venue is not None
        if venue is None:
            venue, repository = venues[0]
            ours, theirs = set(wanted.split()), set(_venue_key(venue).split())
            # A preprint copy, an abbreviation or a partly matching name isn't proof against it.
            short = "." in value or (value.isupper() and len(value) <= 8)
            if repository or short or not ours or ours <= theirs or theirs <= ours:
                return _unclear(
                    f"OpenAlex lists the venue as {venue}, which may not rule out {value}.",
                    url=url,
                    quote=venue,
                    source_date=source_date,
                    warnings=warnings,
                )
        stance = "supports" if matches else "contradicts"
        why = (
            f"OpenAlex lists the venue as {venue}."
            if matches
            else f"OpenAlex lists the venue as {venue}, not {value}."
        )
        return [
            Evidence(
                source=SOURCE,
                url=url,
                quote=venue,
                stance=stance,
                why=why,
                source_date=source_date,
                warnings=warnings,
            )
        ]

    if field == "cited_by":
        if not value:
            return _unclear(
                "Paper claim is missing the citation count.",
                url=url,
                source_date=source_date,
                warnings=warnings,
            )
        cited = work.get("cited_by_count")
        if isinstance(cited, bool) or not isinstance(cited, int):
            return _unclear(
                "OpenAlex does not list a citation count for this paper.",
                url=url,
                source_date=source_date,
                warnings=warnings,
            )
        quote = f"cited_by_count: {cited}"
        try:
            matches = same_number(value, float(cited), live=True)
        except ValueError:
            return _unclear(
                f"Could not compare claimed citation count {value!r}.",
                url=url,
                quote=quote,
                source_date=source_date,
                warnings=warnings,
            )
        stance = "supports" if matches else "contradicts"
        why = (
            f"OpenAlex reports {cited} citations, matching {value}."
            if matches
            else f"OpenAlex reports {cited} citations, not {value}."
        )
        return [
            Evidence(
                source=SOURCE,
                url=url,
                quote=quote,
                stance=stance,
                why=why,
                source_date=source_date,
                warnings=warnings,
            )
        ]

    if field == "retracted":
        is_retracted = work.get("is_retracted")
        if not isinstance(is_retracted, bool):
            return _unclear(
                "OpenAlex does not report retraction status for this paper.",
                url=url,
                source_date=source_date,
                warnings=warnings,
            )
        claimed_retracted = _parse_bool(value) if value else None
        if claimed_retracted is None:
            return _unclear(
                f"Could not interpret retracted value {value!r}.",
                url=url,
                quote=f"is_retracted: {str(is_retracted).lower()}",
                source_date=source_date,
                warnings=warnings,
            )
        quote = f"is_retracted: {str(is_retracted).lower()}"
        matches = claimed_retracted == is_retracted
        stance = "supports" if matches else "contradicts"
        status_word = "retracted" if is_retracted else "not retracted"
        why = f"OpenAlex marks this paper as {status_word}."
        return [
            Evidence(
                source=SOURCE,
                url=url,
                quote=quote,
                stance=stance,
                why=why,
                source_date=source_date,
                warnings=warnings,
            )
        ]

    return _unclear(
        f"Unsupported paper field: {field}.",
        url=url,
        source_date=source_date,
        warnings=warnings,
    )
