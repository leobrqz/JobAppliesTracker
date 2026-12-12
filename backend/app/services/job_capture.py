"""Fast job-posting capture from a URL, with SSRF protection.

The page is treated as untrusted data: only http/https on ports 80/443 is
fetched, local and private addresses are rejected (including after redirects),
the response is size-limited, and the HTML is parsed with the standard library
only. The extracted fields are suggestions for a human to review; nothing is
saved here.
"""

from __future__ import annotations

import html as html_lib
import http.client
import ipaddress
import json
import re
import socket
import ssl
from dataclasses import dataclass
from decimal import Decimal
from html.parser import HTMLParser
from typing import Any, Iterator, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from urllib.request import (
    HTTPHandler,
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    Request,
    build_opener,
)

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.job_platform import JobPlatform
from app.schemas.job_capture import DuplicateMatch
from app.services.application import normalize_search

MAX_FETCH_BYTES = 2 * 1024 * 1024
MAX_DESCRIPTION_CHARS = 100_000
FETCH_TIMEOUT_SECONDS = 8.0
MAX_REDIRECTS = 3
ALLOWED_PORTS = {80, 443}
TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "igshid",
    "yclid",
    "ref",
    "ref_src",
    "source",
}
BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa", ".lan")
USER_AGENT = "JobAppliesTracker/0.3 (local job tracker)"

_UNSAFE_HTML = re.compile(r"(?is)<(script|style|noscript|template|svg)\b[^>]*>.*?</\1>")
_BREAK_TAGS = re.compile(r"(?is)<(br|/p|/div|/li|/h[1-6])\b[^>]*>")
_ANY_TAG = re.compile(r"(?s)<[^>]+>")
_SPACES = re.compile(r"[ \t\f\v]+")
_BLANK_LINES = re.compile(r"\n{3,}")


@dataclass(frozen=True)
class FetchedPage:
    url: str
    html: str


@dataclass(frozen=True)
class ParsedJob:
    fields: dict[str, Any]
    description: Optional[str]
    warnings: list[str]
    source: str


def normalize_job_url(raw: str) -> str:
    """Return a stable http(s) URL, or raise HTTPException for unsafe input."""
    value = (raw or "").strip()
    if not value:
        raise HTTPException(status_code=422, detail="A job URL is required")
    if "://" not in value:
        value = f"https://{value}"
    try:
        parsed = urlparse(value)
        parsed_port = parsed.port
    except ValueError as error:
        raise HTTPException(status_code=422, detail="The URL is invalid") from error
    if parsed.scheme.lower() not in {"http", "https"}:
        raise HTTPException(status_code=422, detail="Only http and https URLs are supported")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="URLs with credentials are not allowed")
    host = (parsed.hostname or "").strip().rstrip(".")
    if not host:
        raise HTTPException(status_code=422, detail="The URL has no host")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as error:
        raise HTTPException(status_code=422, detail="The URL host is invalid") from error
    scheme = parsed.scheme.lower()
    default_port = 443 if scheme == "https" else 80
    port = parsed_port or default_port
    if port not in ALLOWED_PORTS:
        raise HTTPException(status_code=400, detail="Only ports 80 and 443 are allowed")
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_PARAMS
    ]
    path = parsed.path or "/"
    bracketed = f"[{host}]" if ":" in host else host
    netloc = f"{bracketed}:{port}" if port != default_port else bracketed
    return urlunparse((scheme, netloc, path, "", urlencode(query, doseq=True), ""))


def _is_blocked_hostname(host: str) -> bool:
    lowered = host.lower()
    return lowered == "localhost" or lowered.endswith(BLOCKED_HOST_SUFFIXES)


_CGNAT = ipaddress.ip_network("100.64.0.0/10")


def _is_blocked_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return True
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    # is_global is False for CGNAT (100.64.0.0/10) on Python 3.11 and for
    # documentation/reserved ranges; the explicit network keeps older
    # interpreters covered too.
    if isinstance(address, ipaddress.IPv4Address) and address in _CGNAT:
        return True
    return any(
        (
            not address.is_global,
            address.is_private,
            address.is_loopback,
            address.is_link_local,
            address.is_multicast,
            address.is_reserved,
            address.is_unspecified,
        )
    )


def _pinned_address(host: str, port: int) -> str:
    """Resolve once, validate every answer and return the IP to connect to.

    The returned address is used for the TCP connection, so a hostname that
    changes between DNS lookups cannot redirect the request to a private
    address (DNS rebinding). The Host header and TLS SNI still use the name.
    """
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as error:
        raise HTTPException(status_code=502, detail="The job URL host could not be resolved") from error
    if not addresses:
        raise HTTPException(status_code=502, detail="The job URL host could not be resolved")
    if any(_is_blocked_ip(info[4][0]) for info in addresses):
        raise HTTPException(status_code=400, detail="Local and private addresses are blocked")
    return addresses[0][4][0]


def _validate_network_target(url: str) -> None:
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").rstrip(".")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="The URL is invalid") from error
    if not host:
        raise HTTPException(status_code=422, detail="The URL has no host")
    if _is_blocked_hostname(host):
        raise HTTPException(status_code=400, detail="Local and private addresses are blocked")
    _pinned_address(host, port)


def _peer_matches(sock: socket.socket, pinned_ip: str) -> bool:
    try:
        peer = sock.getpeername()[0]
        return ipaddress.ip_address(str(peer).split("%", 1)[0]) == ipaddress.ip_address(
            pinned_ip.split("%", 1)[0]
        )
    except (OSError, ValueError):
        return False


def _pinned_connection_class(base: type, pinned_ip: str):
    class PinnedConnection(base):  # type: ignore[misc, valid-type]
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._pinned_ip = pinned_ip

        def connect(self) -> None:
            sock = socket.create_connection(
                (self._pinned_ip, self.port), self.timeout, self.source_address
            )
            if not _peer_matches(sock, self._pinned_ip):
                sock.close()
                raise OSError("connection did not reach the validated address")
            if isinstance(self, http.client.HTTPSConnection):
                if self._tunnel_host:
                    self.sock = sock
                    self._tunnel()
                context = self._context or ssl._create_default_https_context()
                self.sock = context.wrap_socket(
                    sock, server_hostname=self._tunnel_host or self.host
                )
            else:
                self.sock = sock

    return PinnedConnection


class _PinnedHTTPHandler(HTTPHandler):
    def http_open(self, req):
        parsed = urlparse(req.full_url)
        host = req.host or parsed.hostname
        port = parsed.port or 80
        pinned_ip = _pinned_address(host, port)
        return self.do_open(_pinned_connection_class(http.client.HTTPConnection, pinned_ip), req)


class _PinnedHTTPSHandler(HTTPSHandler):
    def https_open(self, req):
        parsed = urlparse(req.full_url)
        host = req.host or parsed.hostname
        port = parsed.port or 443
        pinned_ip = _pinned_address(host, port)
        return self.do_open(
            _pinned_connection_class(http.client.HTTPSConnection, pinned_ip),
            req,
            context=self._context,
            check_hostname=self._check_hostname,
        )


class _SafeRedirects(HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS
    max_repeats = 1

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        normalized = normalize_job_url(newurl)
        _validate_network_target(normalized)
        return super().redirect_request(req, fp, code, msg, headers, normalized)


def _decode_html(raw: bytes, charset: Optional[str]) -> str:
    candidate = (charset or "").strip()
    if not candidate:
        match = re.search(rb"<meta[^>]+charset=[\"']?([\w.-]+)", raw[:4096], re.IGNORECASE)
        candidate = match.group(1).decode("ascii", "ignore") if match else "utf-8"
    try:
        return raw.decode(candidate, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _https_context() -> Optional[ssl.SSLContext]:
    """Prefer certifi's CA bundle; fall back to the interpreter defaults."""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except (ImportError, OSError, ssl.SSLError):
        try:
            return ssl.create_default_context()
        except ssl.SSLError:
            return None


def fetch_job_page(raw_url: str) -> FetchedPage:
    """Download a public HTML job page, rejecting unsafe targets and redirects."""
    url = normalize_job_url(raw_url)
    _validate_network_target(url)
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1",
        },
    )
    context = _https_context()
    handlers = [
        ProxyHandler({}),
        _SafeRedirects(),
        _PinnedHTTPHandler(),
        _PinnedHTTPSHandler(context=context),
    ]
    opener = build_opener(*handlers)
    try:
        with opener.open(request, timeout=FETCH_TIMEOUT_SECONDS) as response:
            final_url = normalize_job_url(response.geturl())
            _validate_network_target(final_url)
            content_type = (response.headers.get_content_type() or "").lower()
            if content_type not in {"text/html", "application/xhtml+xml"}:
                raise HTTPException(
                    status_code=415,
                    detail="The URL did not return an HTML page",
                )
            declared = response.headers.get("Content-Length")
            if declared and declared.isdigit() and int(declared) > MAX_FETCH_BYTES:
                raise HTTPException(status_code=413, detail="The job page is too large")
            raw = response.read(MAX_FETCH_BYTES + 1)
            if len(raw) > MAX_FETCH_BYTES:
                raise HTTPException(status_code=413, detail="The job page is too large")
            charset = response.headers.get_content_charset()
            return FetchedPage(url=final_url, html=_decode_html(raw, charset))
    except HTTPException:
        raise
    except HTTPError as error:
        raise HTTPException(
            status_code=502,
            detail=f"The job page returned HTTP {error.code}",
        ) from error
    except (TimeoutError, socket.timeout) as error:
        raise HTTPException(status_code=504, detail="The job page timed out") from error
    except URLError as error:
        if isinstance(error.reason, (TimeoutError, socket.timeout)):
            raise HTTPException(status_code=504, detail="The job page timed out") from error
        raise HTTPException(status_code=502, detail="The job page could not be fetched") from error
    except OSError as error:
        raise HTTPException(status_code=502, detail="The job page could not be fetched") from error


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.meta: dict[str, str] = {}
        self.body_parts: list[str] = []
        self.json_ld: list[Any] = []
        self._head_depth = 0
        self._skip_depth = 0
        self._in_title = False
        self._script_type = ""
        self._script_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attributes = {key.lower(): (value or "") for key, value in attrs}
        if tag == "head":
            self._head_depth += 1
        if tag == "title":
            self._in_title = True
        if tag == "meta":
            key = (attributes.get("property") or attributes.get("name") or "").strip().lower()
            content = attributes.get("content", "").strip()
            if key and content and key not in self.meta:
                self.meta[key] = content
        if tag == "script":
            script_type = attributes.get("type", "").lower()
            if "ld+json" in script_type:
                self._script_type = script_type
                self._script_parts = []
            self._skip_depth += 1
        elif tag in {"style", "noscript", "template", "svg"}:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "head" and self._head_depth > 0:
            self._head_depth -= 1
        if tag == "title":
            self._in_title = False
        if tag == "script":
            if self._script_type:
                try:
                    self.json_ld.append(json.loads("".join(self._script_parts)))
                except (TypeError, ValueError):
                    pass
                self._script_type = ""
                self._script_parts = []
            if self._skip_depth > 0:
                self._skip_depth -= 1
        elif tag in {"style", "noscript", "template", "svg"} and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._script_type:
            self._script_parts.append(data)
            return
        if self._in_title:
            self.title_parts.append(data)
            return
        if self._head_depth == 0 and self._skip_depth == 0:
            self.body_parts.append(data)


def clean_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = html_lib.unescape(str(value))
    text = _UNSAFE_HTML.sub(" ", text)
    text = _BREAK_TAGS.sub("\n", text)
    text = _ANY_TAG.sub(" ", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    text = _BLANK_LINES.sub("\n\n", text).strip()
    return text or None


def _iter_job_postings(node: Any, depth: int = 0) -> Iterator[dict[str, Any]]:
    if depth > 8:
        return
    if isinstance(node, dict):
        types = node.get("@type")
        if isinstance(types, str):
            types = [types]
        if isinstance(types, list) and any(str(item).endswith("JobPosting") for item in types):
            yield node
        for value in node.values():
            if isinstance(value, (dict, list)):
                yield from _iter_job_postings(value, depth + 1)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_job_postings(item, depth + 1)


def _first_job_posting(root: Any) -> Optional[dict[str, Any]]:
    return next(_iter_job_postings(root), None)


def _named(value: Any) -> Optional[str]:
    if isinstance(value, dict):
        return clean_text(value.get("name"))
    return clean_text(value)


def _location(value: Any) -> Optional[str]:
    if isinstance(value, list):
        value = value[0] if value else None
    if not isinstance(value, dict):
        return None
    address = value.get("address", value)
    if isinstance(address, str):
        return clean_text(address)
    if not isinstance(address, dict):
        return None
    parts = [
        clean_text(address.get("addressLocality")),
        clean_text(address.get("addressRegion")),
        clean_text(address.get("addressCountry")),
    ]
    return ", ".join(part for part in parts if part) or None


def _salary(value: Any) -> tuple[Optional[Decimal], Optional[str], Optional[str]]:
    if not isinstance(value, dict):
        return None, None, None
    currency = clean_text(value.get("currency"))
    if currency:
        currency = currency.upper()
        if not re.fullmatch(r"[A-Z]{3}", currency):
            currency = None
    amount = value.get("value")
    unit = ""
    if isinstance(amount, dict):
        unit = (clean_text(amount.get("unitText")) or "").lower()
        amount = amount.get("minValue") or amount.get("value") or amount.get("maxValue")
    if amount is None:
        return None, None, None
    try:
        number = Decimal(str(amount))
    except Exception:
        return None, None, None
    if not number.is_finite() or number < 0:
        return None, None, None
    period = {
        "hour": "hourly",
        "hourly": "hourly",
        "month": "monthly",
        "monthly": "monthly",
        "year": "annual",
        "yearly": "annual",
        "annual": "annual",
        "annually": "annual",
    }.get(unit)
    if currency is None or period is None:
        return None, None, None
    return number, currency, period


def _employment_type(value: Any) -> Optional[str]:
    if isinstance(value, list):
        value = value[0] if value else None
    text = clean_text(value)
    if not text:
        return None
    labels = {
        "FULL_TIME": "full-time",
        "PART_TIME": "part-time",
        "CONTRACTOR": "contract",
        "TEMPORARY": "temporary",
        "INTERN": "internship",
        "VOLUNTEER": "volunteer",
        "PER_DIEM": "per diem",
        "OTHER": "other",
    }
    return labels.get(text.upper(), text)


def _infer_work_mode(text: str, job_location_type: Any) -> Optional[str]:
    lowered = normalize_search(text)
    location_type = normalize_search(clean_text(job_location_type) or "")
    if "telecommute" in location_type:
        return "remote"
    if any(word in lowered for word in ("hybrid", "hibrido", "híbrido", "misto")):
        return "hybrid"
    if any(word in lowered for word in ("remote", "remoto", "home office", "teletrabalho", "anywhere")):
        return "remote"
    if any(word in lowered for word in ("on-site", "onsite", "presencial", "in office", "no escritorio")):
        return "onsite"
    return None


def _infer_seniority(text: str) -> Optional[str]:
    lowered = normalize_search(text)
    if any(word in lowered for word in ("estagio", "estágio", "estagiario", "intern", "trainee")):
        return "intern"
    if any(word in lowered for word in ("junior", "júnior", "entry level", "jr")):
        return "junior"
    if any(word in lowered for word in ("pleno", "mid-level", "mid level", "intermediate")):
        return "mid"
    if any(word in lowered for word in ("principal", "staff")):
        return "staff"
    if any(word in lowered for word in ("lead", "lider", "líder", "head of")):
        return "lead"
    if any(word in lowered for word in ("senior", "sênior", "sr")):
        return "senior"
    return None


def _clean_title(title: Optional[str], site_names: list[str]) -> Optional[str]:
    if not title:
        return None
    text = title.strip()
    for separator in (" | ", " - ", " – ", " — "):
        if separator in text:
            head, tail = text.rsplit(separator, 1)
            if any(site.lower() in tail.lower() for site in site_names if site):
                text = head.strip()
                break
    return text[:255] or None


def _parse_json_ld(parser: _PageParser) -> Optional[dict[str, Any]]:
    for document in parser.json_ld:
        posting = _first_job_posting(document)
        if posting is not None:
            return posting
    return None


def parse_job_page(html: str) -> ParsedJob:
    parser = _PageParser()
    parser.feed(html)
    parser.close()

    warnings: list[str] = []
    posting = _parse_json_ld(parser)
    site_name = parser.meta.get("og:site_name")
    title = _clean_title(
        clean_text(posting.get("title") or posting.get("name")) if posting else None,
        [site_name or ""],
    )
    if not title:
        title = _clean_title(parser.meta.get("og:title") or "".join(parser.title_parts), [site_name or ""])
    company = None
    description = None
    location = None
    work_mode = None
    contract_type = None
    seniority = None
    salary = currency = period = None
    job_location_type = None
    source = "body"

    if posting:
        source = "json-ld"
        company = _named(posting.get("hiringOrganization"))
        description = clean_text(posting.get("description"))
        location = _location(posting.get("jobLocation"))
        work_mode = _infer_work_mode(
            " ".join(filter(None, [title or "", description or "", location or ""])),
            posting.get("jobLocationType"),
        )
        contract_type = _employment_type(posting.get("employmentType"))
        salary, currency, period = _salary(posting.get("baseSalary"))
    if not description:
        description = clean_text(parser.meta.get("og:description") or parser.meta.get("description"))
        if description:
            source = "meta" if source == "body" else source
    if not description:
        body_text = clean_text(" ".join(parser.body_parts))
        description = body_text
    if not company:
        company = clean_text(parser.meta.get("company") or parser.meta.get("og:company"))
    if not work_mode:
        work_mode = _infer_work_mode(
            " ".join(filter(None, [title or "", description or ""])),
            job_location_type,
        )
    if not seniority:
        seniority = _infer_seniority(" ".join(filter(None, [title or "", description or ""])))
    if description and len(description) > MAX_DESCRIPTION_CHARS:
        description = description[:MAX_DESCRIPTION_CHARS].rstrip()
        warnings.append("Description was truncated to 100000 characters")
    if not title:
        warnings.append("Could not detect the job title; review it before saving")
    if not company:
        warnings.append("Could not detect the company; review it before saving")
    if not description:
        warnings.append("Could not copy the job description from this page")
    if posting is None:
        warnings.append("No structured JobPosting data was found; fields came from page metadata")
    if salary is not None and description and len(description) < 80:
        warnings.append("The copied description looks short; check the page before saving")

    return ParsedJob(
        fields={
            "job_title": title,
            "company": company,
            "location": location,
            "work_mode": work_mode,
            "contract_type": contract_type,
            "seniority": seniority,
            "salary": salary,
            "salary_currency": currency,
            "pay_period": period,
        },
        description=description,
        warnings=warnings,
        source=source,
    )


def _url_key(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    try:
        return normalize_job_url(value)
    except HTTPException:
        return value.strip().lower()


def match_platform(db: Session, url: str, site_name: Optional[str] = None) -> Optional[JobPlatform]:
    host = (urlparse(url).hostname or "").lower()
    platforms = db.query(JobPlatform).order_by(JobPlatform.id).all()
    for platform in platforms:
        for candidate in (platform.base_url, platform.applications_url):
            if not candidate:
                continue
            candidate_host = (urlparse(candidate).hostname or "").lower()
            if candidate_host and (host == candidate_host or host.endswith(f".{candidate_host}")):
                return platform
    if site_name:
        wanted = normalize_search(site_name)
        for platform in platforms:
            name = normalize_search(platform.name)
            if name and (name == wanted or name in wanted):
                return platform
    return next((platform for platform in platforms if platform.name.lower() == "direct"), None)


def find_duplicates(
    db: Session,
    *,
    url: Optional[str],
    company: Optional[str],
    job_title: Optional[str],
    exclude_application_id: Optional[int] = None,
    limit: int = 10,
) -> list[DuplicateMatch]:
    wanted_url = _url_key(url)
    wanted_company = normalize_search(company) if company and company.strip() else ""
    wanted_title = normalize_search(job_title) if job_title and job_title.strip() else ""
    matches: list[DuplicateMatch] = []
    for application in db.query(Application).all():
        if exclude_application_id is not None and application.id == exclude_application_id:
            continue
        match_type = None
        if wanted_url and _url_key(application.application_url) == wanted_url:
            match_type = "url"
        elif (
            wanted_company
            and wanted_title
            and normalize_search(application.company or "") == wanted_company
            and normalize_search(application.job_title) == wanted_title
        ):
            match_type = "company_role"
        if match_type is None:
            continue
        matches.append(
            DuplicateMatch(
                application_id=application.id,
                job_title=application.job_title,
                company=application.company,
                status=application.status,
                archived=application.archived_at is not None,
                application_url=application.application_url,
                match_type=match_type,
            )
        )
        if len(matches) >= limit:
            break
    return matches


def preview_job(
    db: Session,
    raw_url: str,
    company: Optional[str] = None,
    job_title: Optional[str] = None,
    exclude_application_id: Optional[int] = None,
):
    page = fetch_job_page(raw_url)
    parsed = parse_job_page(page.html)
    fields = parsed.fields
    platform = match_platform(db, page.url, None)
    fields["platform_id"] = platform.id if platform else None
    fields["platform_name"] = platform.name if platform else None
    duplicates = find_duplicates(
        db,
        url=page.url,
        company=company or fields.get("company"),
        job_title=job_title or fields.get("job_title"),
        exclude_application_id=exclude_application_id,
    )
    return page, parsed, fields, duplicates
