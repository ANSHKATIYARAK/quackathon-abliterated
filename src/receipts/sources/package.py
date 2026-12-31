"""OSV vulnerability and GitHub repository package source."""

from __future__ import annotations

import re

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
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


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


def _normalize_version(ver: str) -> str:
    return ver.strip().lstrip("vV")


def _normalize_license(text: str) -> str:
    cleaned = _NON_ALNUM_RE.sub(" ", text.lower()).strip()
    if cleaned.endswith(" license"):
        cleaned = cleaned[: -len(" license")].strip()
    return cleaned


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
        return [Call(route_id="osv:post:/v1/query", body=body)]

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


def _read_osv(claim: Claim, result: CallResult) -> list[Evidence]:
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
        matches = _normalize_version(value) == _normalize_version(tag)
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
        claimed_norm = _normalize_license(value)
        candidates = {_normalize_license(x) for x in (spdx, lic_name) if x}
        matches = bool(claimed_norm) and claimed_norm in candidates
        display = spdx or lic_name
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
        return _read_osv(claim, result)
    return _read_github(claim, result, field)
