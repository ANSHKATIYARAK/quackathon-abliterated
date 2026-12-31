"""OSV vulnerability and GitHub repository package source."""

from __future__ import annotations

import re
from urllib.parse import unquote

from receipts.contracts import Call, CallResult, Claim, Evidence
from receipts.sources.numbers import same_number

OSV_SOURCE = "OSV"
OSV_URL = "https://osv.dev"
GITHUB_SOURCE = "GitHub"
GITHUB_URL = "https://github.com"

_ECOSYSTEM_MAP: dict[str, str] = {
    "npm": "npm",
    "pypi": "PyPI",
    "python": "PyPI",
    "go": "Go",
    "golang": "Go",
    "crates.io": "crates.io",
    "rust": "crates.io",
    "cargo": "crates.io",
    "maven": "Maven",
    "nuget": "NuGet",
    "packagist": "Packagist",
    "rubygems": "RubyGems",
    "hex": "Hex",
    "pub": "Pub",
}

_GITHUB_URL_RE = re.compile(r"^(?:https?://)?(?:www\.)?github\.com/", re.IGNORECASE)
_ABSOLUTE_SAFETY_RE = re.compile(
    r"\b(?:zero[- ]?day|0[- ]?day|undiscovered|guaranteed|100%\s*(?:free|safe)|completely\s+safe|bug[- ]?free|unhackable)\b",
    re.IGNORECASE,
)
_NEGATION_RE = re.compile(
    r"\b(?:not|never|no\s+longer|doesn'?t|does\s+not|isn'?t|is\s+not|wasn'?t|was\s+not|missing|deleted|non[- ]?existent)\b",
    re.IGNORECASE,
)


def _parse_bool(value: str) -> bool | None:
    low = value.strip().lower()
    if low in {"true", "yes", "1"}:
        return True
    if low in {"false", "no", "0"}:
        return False
    return None


def _parse_repo(repo_str: str) -> tuple[str, str] | None:
    cleaned = _GITHUB_URL_RE.sub("", repo_str.strip()).strip("/")
    cleaned = cleaned.removesuffix(".git")
    parts = [p for p in cleaned.split("/") if p]
    if len(parts) >= 2:
        return parts[0], parts[1]
    return None


def _normalize_ecosystem(eco: str) -> str:
    stripped = eco.strip()
    return _ECOSYSTEM_MAP.get(stripped.lower(), stripped)


def _version(text: str) -> tuple[str, list[int]] | None:
    """Split a tag into what comes before the version and its numbers: "vite@1.2.3" ->
    ("vite", [1, 2, 3]). None for pre-releases and anything else we can't compare safely."""
    match = re.fullmatch(
        r"(.*?)[\s@/_-]*(?:\bv|(?<=[\s@/_-])v)?(\d+(?:\.\d+)*)", text.strip(), re.IGNORECASE
    )
    if not match:
        return None
    before = match[1].strip(" @/_-").lower()
    if re.search(r"\d", before):
        return None
    return before, [int(part) for part in match[2].split(".")]


def _compare_versions(claimed: str, tag: str) -> bool | None:
    """True or False when sure. "19" matches 19.2.3, because it names the whole 19 line."""
    if claimed.strip().lower().lstrip("v") == tag.strip().lower().lstrip("v"):
        return True
    wanted, actual = _version(claimed), _version(tag)
    if not wanted or not actual:
        return None
    short, full = wanted[1], actual[1]
    full = full + [0] * (len(short) - len(full))
    if full[: len(short)] == short:
        return True
    # A tag like "vite@1.2.3" can belong to another package in the same repository.
    return False if actual[0] in {"", "v", "version", "release", "rel"} else None


# Checked in order, so "Lesser General Public" is LGPL and not GPL.
_LICENSE_FAMILIES = [
    ("agpl", r"\bagpl|affero"),
    ("lgpl", r"\blgpl|lesser general public"),
    ("gpl", r"\bgpl|general public licen[sc]e"),
    ("apache", r"\bapache"),
    ("mit", r"\bmit\b"),
    ("bsd", r"\bbsd"),
    ("mpl", r"\bmpl|mozilla"),
    ("isc", r"\bisc\b"),
    ("epl", r"\bepl|eclipse"),
    ("unlicense", r"\bunlicense"),
    ("boost", r"\bboost|\bbsl 1"),
    ("cc0", r"\bcc0"),
]


def _license(text: str) -> tuple[str, str] | None:
    """ "Apache License, Version 2.0" -> ("apache", "2"). None if it isn't one known license."""
    low = re.sub(r"[^a-z0-9.]+", " ", text.lower()).strip()
    if re.search(r"\b(or|and|dual)\b", low.replace("new or revised", "3")):
        return None
    family = next((name for name, pattern in _LICENSE_FAMILIES if re.search(pattern, low)), None)
    if family is None:
        return None
    if family == "cc0":
        return family, ""
    low = low.replace("new or revised", "3").replace("simplified", "2").replace("three", "3")
    number = re.search(r"\d+(?:\.\d+)?", low.replace("two", "2"))
    return family, number[0].removesuffix(".0") if number else ""


def _compare_licenses(claimed: str, actual: list[str]) -> bool | None:
    """True or False when sure. "BSD" matches BSD-3-Clause, but "BSD-2-Clause" does not."""
    if claimed.strip().lower() in {name.strip().lower() for name in actual}:
        return True
    wanted = _license(claimed)
    known = next((found for name in actual if (found := _license(name))), None)
    if wanted is None or known is None:
        return None
    if wanted[0] != known[0]:
        return False
    return True if not wanted[1] or not known[1] else wanted[1] == known[1]


def _registry_url(name: str, ecosystem: str, version: str) -> str | None:
    """The official page that proves this package and version exist."""
    if not version or not re.fullmatch(r"[\w.+-]+", version):
        return None
    if ecosystem == "npm" and re.fullmatch(r"(@[\w.~-]+/)?[\w.~-]+", name):
        return f"https://registry.npmjs.org/{name.replace('/', '%2F')}/{version}"
    if ecosystem == "PyPI" and re.fullmatch(r"[\w.-]+", name):
        return f"https://pypi.org/pypi/{name}/{version}/json"
    return None


def _is_published(result: CallResult | None) -> bool:
    """Firecrawl answers 200 even for a missing page, so check the page's own status."""
    body = result.body if result and result.ok else None
    data = body.get("data") if isinstance(body, dict) else None
    if isinstance(data, dict) and isinstance(data.get("metadata"), dict):
        return data["metadata"].get("statusCode") == 200
    return False


def plan(claim: Claim) -> list[Call]:
    field = (claim.facts.get("field") or "").strip()
    if field == "vulnerable":
        name = (claim.facts.get("name") or "").strip()
        ecosystem = _normalize_ecosystem(claim.facts.get("ecosystem") or "")
        if not name or not ecosystem:
            return []
        body: dict[str, object] = {"package": {"name": name, "ecosystem": ecosystem}}
        version = (claim.facts.get("version") or "").strip()
        if version:
            body["version"] = version
        calls = [Call(route_id="osv:post:/v1/query", body=body)]
        page = _registry_url(name, ecosystem, version)
        if page and _parse_bool(claim.facts.get("value") or "") is False:
            calls.append(Call(route_id="firecrawl:post:/scrape", body={"url": page}))
        return calls

    if field in {"latest_version", "license", "stars", "exists"}:
        parsed = _parse_repo(claim.facts.get("repo") or "")
        if not parsed:
            return []
        owner, repo = parsed
        if field == "latest_version":
            return [
                Call(
                    route_id="github:get:/repos/{owner}/{repo}/releases/latest",
                    path_params={"owner": owner, "repo": repo},
                )
            ]
        return [
            Call(
                route_id="github:get:/repos/{owner}/{repo}",
                path_params={"owner": owner, "repo": repo},
            )
        ]

    return []


def backup(claim: Claim, results: list[CallResult]) -> list[Call]:
    """GitHub limits how often Produck's shared address may ask. Read the public page instead."""
    if not results or not results[0].call.route_id.startswith("github:"):
        return []
    if results[0].ok or results[0].status in {301, 404}:
        return []
    params = results[0].call.path_params
    page = f"{GITHUB_URL}/{params['owner']}/{params['repo']}"
    if results[0].call.route_id.endswith("/releases/latest"):
        page += "/releases/latest"
    # Without the menus, file list and README, big pages stay under Produck's size limit.
    skip = ["header", "footer", "nav", "table", "article"]
    body = {"url": page, "onlyMainContent": False, "excludeTags": skip}
    return [Call(route_id="firecrawl:post:/scrape", body=body)]


def _read_github_page(claim: Claim, result: CallResult, field: str) -> list[Evidence]:
    """Turn the public page into the same answer the API gives, quoting the page."""
    asked = str((result.call.body or {}).get("url") or "")
    owner, repo = _parse_repo(asked) or ("", "")
    data = result.body.get("data") if result.ok and isinstance(result.body, dict) else None
    meta = data.get("metadata") if isinstance(data, dict) else None
    if not isinstance(meta, dict) or not repo:
        return _unclear(GITHUB_SOURCE, "GitHub's page could not be read.", asked or GITHUB_URL)
    text, title = str(data.get("markdown") or ""), str(meta.get("title") or "")
    url, status = str(meta.get("url") or asked), meta.get("statusCode")
    quote, body = title, {"html_url": url}
    if status == 200 and field == "exists":
        body["full_name"] = "/".join(_parse_repo(url) or (owner, repo))
    elif status == 200 and field == "latest_version" and "/releases/tag/" in url:
        body["tag_name"] = unquote(url.split("/releases/tag/")[1])
    elif status == 200 and field == "license":
        found = re.search(r"^\W*\[?([\w.+-]+(?: [\w.+-]+){0,3}) license\]\(", text, re.MULTILINE)
        if found:
            quote, body["license"] = f"{found[1]} license", {"spdx_id": found[1]}
    elif status == 200 and field == "stars":
        found = re.search(r"\[?\**([\d.,]+k?)\**\s+stars\b", text)
        if found:
            quote = found[0].strip("[")
            number = found[1].replace(",", "")
            stars = float(number.rstrip("k")) * (1000 if number.endswith("k") else 1)
            body["stargazers_count"] = round(stars)
    call = Call(route_id="github:page", path_params={"owner": owner, "repo": repo})
    answer = CallResult(call=call, ok=status == 200, status=status, body=body)
    evidence = _read_github(claim, answer, field)
    return [e.model_copy(update={"quote": quote if e.quote else ""}) for e in evidence]


def _unclear(
    source: str,
    why: str,
    url: str,
    quote: str = "",
    warnings: list[str] | None = None,
) -> list[Evidence]:
    return [
        Evidence(
            source=source,
            url=url,
            quote=quote,
            stance="unclear",
            why=why,
            warnings=warnings or [],
        )
    ]


def _read_osv(
    claim: Claim, result: CallResult, registry: CallResult | None = None
) -> list[Evidence]:
    value = (claim.facts.get("value") or "").strip()
    claimed_vuln = _parse_bool(value) if value else None
    if claimed_vuln is None:
        return _unclear(
            OSV_SOURCE, "Package claim is missing a boolean vulnerability value.", OSV_URL
        )

    if not result.ok:
        status_note = f"HTTP {result.status}" if result.status is not None else "a request error"
        return _unclear(OSV_SOURCE, f"OSV could not be reached ({status_note}).", OSV_URL)

    body = result.body
    if not isinstance(body, dict):
        return _unclear(OSV_SOURCE, "OSV returned an unexpected response.", OSV_URL)

    vulns = body.get("vulns")
    if isinstance(vulns, list) and len(vulns) > 0:
        first = vulns[0] if isinstance(vulns[0], dict) else {}
        vid = str(first.get("id") or "")
        quote = str(first.get("summary") or vid)
        url = f"{OSV_URL}/vulnerability/{vid}" if vid else OSV_URL
        count = len(vulns)
        version = (claim.facts.get("version") or "").strip()
        if not version:
            return _unclear(
                OSV_SOURCE,
                f"OSV lists {count} problem(s) across all versions, and the claim names no version.",
                url,
                quote=quote,
            )
        stance = "supports" if claimed_vuln else "contradicts"
        why = f"OSV lists {count} known security problem(s) for this package."
        return [
            Evidence(
                source=OSV_SOURCE,
                url=url,
                quote=quote,
                stance=stance,
                why=why,
            )
        ]

    if claimed_vuln is False and _ABSOLUTE_SAFETY_RE.search(claim.text):
        return _unclear(
            OSV_SOURCE,
            "OSV only tracks known vulnerabilities and cannot guarantee a package is free of undiscovered bugs.",
            OSV_URL,
            quote="{}",
        )
    if claimed_vuln is False and not _is_published(registry):
        return _unclear(
            OSV_SOURCE,
            "OSV lists no problems, but we couldn't confirm that this package and version exist.",
            OSV_URL,
            quote="{}",
        )
    if claimed_vuln is False:
        return [
            Evidence(
                source=OSV_SOURCE,
                url=OSV_URL,
                quote="{}",
                stance="supports",
                why="OSV found no known problems, though this does not prove the package is safe.",
            )
        ]
    return _unclear(
        OSV_SOURCE,
        "OSV found no known problems, which does not prove the package is safe.",
        OSV_URL,
        quote="{}",
    )


def _read_github(claim: Claim, result: CallResult, field: str) -> list[Evidence]:
    params = result.call.path_params
    owner = params.get("owner", "")
    repo = params.get("repo", "")
    default_url = f"{GITHUB_URL}/{owner}/{repo}" if owner and repo else GITHUB_URL
    value = (claim.facts.get("value") or "").strip()

    if result.status == 301:
        raw_msg = (
            str(result.body.get("message") or "Moved Permanently")
            if isinstance(result.body, dict)
            else "Moved Permanently"
        )
        return _unclear(
            GITHUB_SOURCE,
            "GitHub returned 301 because this repository has moved.",
            default_url,
            quote=raw_msg,
            warnings=["This GitHub repository has moved (HTTP 301)."],
        )

    if result.status == 429:
        return _unclear(GITHUB_SOURCE, "GitHub rate-limited this request (HTTP 429).", default_url)

    if result.status == 404:
        raw_msg = (
            str(result.body.get("message") or "Not Found")
            if isinstance(result.body, dict)
            else "Not Found"
        )
        if field == "exists":
            claimed_exists = _parse_bool(value) if value else True
            text_no_repo = claim.text
            if owner and repo:
                text_no_repo = re.sub(
                    re.escape(f"{owner}/{repo}"), "", text_no_repo, flags=re.IGNORECASE
                )
            if (
                claimed_exists is False
                and re.search(r"\bexists?\b", text_no_repo, re.IGNORECASE)
                and not _NEGATION_RE.search(text_no_repo)
            ):
                claimed_exists = True
            if claimed_exists is True:
                return [
                    Evidence(
                        source=GITHUB_SOURCE,
                        url=default_url,
                        quote=raw_msg,
                        stance="contradicts",
                        why="GitHub returned 404; this repository was not found.",
                    )
                ]
            if claimed_exists is False:
                return [
                    Evidence(
                        source=GITHUB_SOURCE,
                        url=default_url,
                        quote=raw_msg,
                        stance="supports",
                        why="GitHub returned 404; this repository was not found.",
                    )
                ]
        return _unclear(
            GITHUB_SOURCE,
            "GitHub returned 404 for this repository or release.",
            default_url,
            quote=raw_msg,
        )

    if not result.ok:
        status_note = f"HTTP {result.status}" if result.status is not None else "a request error"
        return _unclear(GITHUB_SOURCE, f"GitHub could not be reached ({status_note}).", default_url)

    body = result.body
    if not isinstance(body, dict) or not body:
        return _unclear(GITHUB_SOURCE, "GitHub returned an empty response.", default_url)

    url = str(body.get("html_url") or default_url)

    if field == "exists":
        full_name = body.get("full_name")
        if not isinstance(full_name, str) or not full_name:
            return _unclear(
                GITHUB_SOURCE, "GitHub response did not include a repository name.", url
            )
        claimed_exists = _parse_bool(value) if value else True
        if claimed_exists is None:
            return _unclear(
                GITHUB_SOURCE,
                f"Could not interpret exists value {value!r}.",
                url,
                quote=f"full_name: {full_name}",
            )
        stance = "supports" if claimed_exists else "contradicts"
        why = (
            f"GitHub lists the repository {full_name}."
            if claimed_exists
            else f"GitHub lists the repository {full_name}, contradicting the claim that it does not exist."
        )
        return [
            Evidence(
                source=GITHUB_SOURCE,
                url=url,
                quote=f"full_name: {full_name}",
                stance=stance,
                why=why,
            )
        ]

    if field == "latest_version":
        if not value:
            return _unclear(GITHUB_SOURCE, "Package claim is missing the claimed version.", url)
        tag = body.get("tag_name")
        if not isinstance(tag, str) or not tag.strip():
            return _unclear(GITHUB_SOURCE, "GitHub did not include a release tag.", url)
        pub = body.get("published_at")
        source_date = pub[:10] if isinstance(pub, str) and len(pub) >= 10 else None
        matches = _compare_versions(value, tag)
        if matches is None:
            return _unclear(
                GITHUB_SOURCE,
                f"GitHub's latest release is {tag}, which can't be compared with {value}.",
                url,
                quote=f"tag_name: {tag}",
            )
        stance = "supports" if matches else "contradicts"
        why = (
            f"GitHub's latest release is {tag}, matching {value}."
            if matches
            else f"GitHub's latest release is {tag}, not {value}."
        )
        return [
            Evidence(
                source=GITHUB_SOURCE,
                url=url,
                quote=f"tag_name: {tag}",
                stance=stance,
                why=why,
                source_date=source_date,
            )
        ]

    if field == "license":
        if not value:
            return _unclear(GITHUB_SOURCE, "Package claim is missing the claimed license.", url)
        lic = body.get("license")
        if not isinstance(lic, dict):
            return _unclear(
                GITHUB_SOURCE, "GitHub does not list a license for this repository.", url
            )
        spdx = lic.get("spdx_id") if isinstance(lic.get("spdx_id"), str) else ""
        lic_name = lic.get("name") if isinstance(lic.get("name"), str) else ""
        if spdx == "NOASSERTION":
            spdx = ""
        if not spdx and not lic_name:
            return _unclear(GITHUB_SOURCE, "GitHub does not list a standard license.", url)
        display = spdx or lic_name
        matches = _compare_licenses(value, [x for x in (spdx, lic_name) if x])
        if matches is None:
            return _unclear(
                GITHUB_SOURCE,
                f"GitHub lists the license as {display}, which can't be compared with {value}.",
                url,
                quote=f"license: {display}",
            )
        stance = "supports" if matches else "contradicts"
        why = (
            f"GitHub lists the license as {display}."
            if matches
            else f"GitHub lists the license as {display}, not {value}."
        )
        return [
            Evidence(
                source=GITHUB_SOURCE,
                url=url,
                quote=f"license: {display}",
                stance=stance,
                why=why,
            )
        ]

    if field == "stars":
        if not value:
            return _unclear(GITHUB_SOURCE, "Package claim is missing the star count.", url)
        stars = body.get("stargazers_count")
        if isinstance(stars, bool) or not isinstance(stars, int):
            return _unclear(GITHUB_SOURCE, "GitHub did not include a star count.", url)
        quote = f"stargazers_count: {stars}"
        try:
            matches = same_number(value, float(stars), live=True)
        except ValueError:
            return _unclear(
                GITHUB_SOURCE,
                f"Could not compare claimed star count {value!r}.",
                url,
                quote=quote,
            )
        stance = "supports" if matches else "contradicts"
        why = (
            f"GitHub reports {stars} stars, matching {value}."
            if matches
            else f"GitHub reports {stars} stars, not {value}."
        )
        return [
            Evidence(
                source=GITHUB_SOURCE,
                url=url,
                quote=quote,
                stance=stance,
                why=why,
            )
        ]

    return _unclear(GITHUB_SOURCE, f"Unsupported package field: {field}.", url)


def read(claim: Claim, results: list[CallResult]) -> list[Evidence]:
    field = (claim.facts.get("field") or "").strip()
    if not field:
        return _unclear(OSV_SOURCE, "Package claim is missing the field to check.", OSV_URL)
    if not results:
        source = OSV_SOURCE if field == "vulnerable" else GITHUB_SOURCE
        url = OSV_URL if field == "vulnerable" else GITHUB_URL
        return _unclear(source, f"No {source} response was received.", url)

    result = results[0]
    if field == "vulnerable":
        return _read_osv(claim, result, results[1] if len(results) > 1 else None)
    if result.call.route_id.startswith("firecrawl:"):
        return _read_github_page(claim, result, field)
    return _read_github(claim, result, field)
