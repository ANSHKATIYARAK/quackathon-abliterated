"""OpenAlex scholarly paper source."""

from __future__ import annotations

import re
from typing import Any

from receipts.contracts import Call, CallResult, Claim, Evidence
from receipts.sources.numbers import same_number

SOURCE = "OpenAlex"
DEFAULT_URL = "https://openalex.org"
RETRACTION_WARNING = "This paper was retracted"

_DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.IGNORECASE)
_RETRACTED_PREFIX_RE = re.compile(r"^retracted(?:\s+article)?\s*:\s*", re.IGNORECASE)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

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


def _normalize_doi(doi: str) -> str:
    cleaned = _DOI_PREFIX_RE.sub("", doi.strip()).strip()
    return f"https://doi.org/{cleaned}" if cleaned else ""


def _normalize_text(text: str) -> str:
    return _NON_ALNUM_RE.sub(" ", text.lower()).strip()


def _normalize_title(title: str) -> str:
    stripped = _RETRACTED_PREFIX_RE.sub("", title.strip())
    return _normalize_text(stripped)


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


def _author_matches(claimed_author: str, actual_authors: list[str]) -> str | None:
    claimed_tokens = _normalize_text(claimed_author).split()
    if not claimed_tokens:
        return None
    for actual in actual_authors:
        actual_tokens = _normalize_text(actual).split()
        if not actual_tokens:
            continue
        if all(tok in actual_tokens for tok in claimed_tokens):
            return actual
    return None


def _venue_matches(claimed_venue: str, actual_venue: str) -> bool:
    c_norm = _normalize_text(claimed_venue)
    a_norm = _normalize_text(actual_venue)
    if not c_norm or not a_norm:
        return False
    if c_norm == a_norm:
        return True
    if c_norm in _VENUE_ALIASES and a_norm in _VENUE_ALIASES[c_norm]:
        return True
    return a_norm in _VENUE_ALIASES and c_norm in _VENUE_ALIASES[a_norm]


def _select_work(claim: Claim, result: CallResult) -> dict[str, Any] | None:
    body = result.body
    if not isinstance(body, dict):
        return None
    if result.call.route_id == "openalex:get:/works/{id}":
        return body if (body.get("id") or body.get("title") or body.get("display_name")) else None

    results = body.get("results")
    if not isinstance(results, list):
        return None
    wanted_title = _normalize_title(claim.facts.get("title") or "")
    if not wanted_title:
        return None

    matches: list[dict[str, Any]] = []
    for item in results:
        if not isinstance(item, dict):
            continue
        title = item.get("title") or item.get("display_name") or ""
        if isinstance(title, str) and _normalize_title(title) == wanted_title:
            matches.append(item)

    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]

    claimed_author = (claim.facts.get("author") or "").strip()
    if claimed_author:
        by_author = [m for m in matches if _author_matches(claimed_author, _extract_authors(m))]
        if len(by_author) == 1:
            return by_author[0]
    return matches[0]


def read(claim: Claim, results: list[CallResult]) -> list[Evidence]:
    field = (claim.facts.get("field") or "").strip()
    value = (claim.facts.get("value") or "").strip()
    if not field:
        return _unclear("Paper claim is missing the field to check.")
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

    work = _select_work(claim, result)
    if work is None:
        return _unclear("No matching paper title was found in OpenAlex.")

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
        matched = _author_matches(claimed_author, authors)
        if matched:
            return [
                Evidence(
                    source=SOURCE,
                    url=url,
                    quote=matched,
                    stance="supports",
                    why=f"OpenAlex lists {matched} as an author.",
                    source_date=source_date,
                    warnings=warnings,
                )
            ]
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
        primary = work.get("primary_location")
        venue = None
        if isinstance(primary, dict):
            src = primary.get("source")
            if isinstance(src, dict) and isinstance(src.get("display_name"), str):
                venue = src["display_name"]
            elif isinstance(primary.get("raw_source_name"), str):
                venue = primary["raw_source_name"]
        if not venue or not venue.strip():
            return _unclear(
                "OpenAlex does not list a publication venue for this paper.",
                url=url,
                source_date=source_date,
                warnings=warnings,
            )
        matches = _venue_matches(value, venue)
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
