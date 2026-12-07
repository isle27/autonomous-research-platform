import ipaddress
import json
import re
import socket
import time
from urllib.parse import urljoin, urlsplit

import httpx
import trafilatura
from trafilatura.settings import use_config

MAX_BYTES = 900_000
MAX_EXCERPT = 950
EXTRACTION_CONFIG = use_config()
EXTRACTION_CONFIG.set("DEFAULT", "MAX_TREE_SIZE", "12000")


def source_url(value):
    if len(value) > 1800 or re.search(r"[\x00-\x20\\]", value):
        raise ValueError("Enter a valid public HTTP or HTTPS URL")
    try:
        url = urlsplit(value)
        if (url.scheme not in {"https", "http"} or not url.hostname or url.username is not None
                or url.password is not None or url.port not in {None, 80 if url.scheme == "http" else 443}):
            raise ValueError
        hostname = url.hostname.lower().rstrip(".")
        if hostname == "localhost" or hostname.endswith((".local", ".internal", ".localhost")):
            raise ValueError
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            if "." not in hostname:
                raise ValueError
        else:
            if not public(address):
                raise ValueError
        return str(httpx.URL(value).copy_with(fragment=None))
    except (ValueError, httpx.InvalidURL):
        raise ValueError("Enter a public HTTP or HTTPS URL on its default port") from None


def public(address):
    if isinstance(address, ipaddress.IPv6Address):
        if address not in ipaddress.IPv6Network("2000::/3") or address.sixtofour or address.teredo:
            return False
    return address.is_global and not address.is_multicast and not address.is_reserved


def pinned_url(value):
    url = httpx.URL(source_url(value))
    hostname = url.raw_host.decode("ascii")
    addresses = {ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(
        hostname, url.port or (443 if url.scheme == "https" else 80), type=socket.SOCK_STREAM
    )}
    if not addresses or any(not public(address) for address in addresses):
        raise ValueError("Source resolves to a restricted address")
    address = min(addresses, key=lambda item: (item.version, int(item)))
    return url.copy_with(host=str(address)), hostname


def retrieve(value):
    deadline = time.monotonic() + 30
    for _ in range(4):
        pinned, hostname = pinned_url(value)
        with httpx.Client(timeout=8, trust_env=False, follow_redirects=False,
                          headers={"User-Agent": "AxiomResearch/1.0", "Accept-Encoding": "identity"}) as client:
            with client.stream("GET", pinned, headers={"Host": hostname},
                               extensions={"sni_hostname": hostname}) as response:
                if response.is_redirect:
                    value = urljoin(value, response.headers["location"])
                    continue
                response.raise_for_status()
                content_type = response.headers.get("content-type", "").lower()
                if not any(media in content_type for media in ("text/html", "text/plain", "application/xhtml+xml")):
                    raise ValueError("Unsupported source content type")
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise ValueError("Compressed source response declined")
                body = bytearray()
                for chunk in response.iter_raw():
                    if time.monotonic() > deadline or len(body) + len(chunk) > MAX_BYTES:
                        raise ValueError("Source exceeded retrieval limits")
                    body.extend(chunk)
                return source_url(value), extract(bytes(body), value, content_type)
    raise ValueError("Source exceeded redirect limits")


def extract(body, url, content_type="text/html"):
    if "text/plain" in content_type:
        title, content, date, author = "", body.decode("utf-8", errors="replace"), "", ""
    else:
        document = trafilatura.bare_extraction(body, url=url, favor_precision=True, with_metadata=True,
                                              include_comments=False, config=EXTRACTION_CONFIG)
        if document is None:
            raise ValueError("No readable text found")
        title, content, date, author = document.title, document.text, document.date, document.author
    content = " ".join((content or "").split())
    if len(content) < 100:
        raise ValueError("Source contained insufficient readable text")
    return {"title": (title or urlsplit(url).hostname or url)[:220], "text": content[:12_000],
            "published": date, "author": (author or "")[:200]}


class SearchUnavailable(Exception):
    """A discovery error with a message safe to store in research reports."""


def search(config, query, limit, *, timeout=12):
    key = config.keenable_api_key.get_secret_value()
    if not key:
        raise SearchUnavailable("Keenable discovery is not configured.")
    messages = {
        401: "Keenable rejected the search credentials.",
        402: "The Keenable search allowance is exhausted.",
        403: "Keenable denied access to search.",
        429: "Keenable is rate limiting searches. Try again later.",
    }
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            with client.stream(
                "POST", "https://api.keenable.ai/v1/search",
                headers={"X-API-Key": key},
                json={"query": query, "max_results": limit, "disable_cards": True},
            ) as response:
                if response.status_code in messages:
                    raise SearchUnavailable(messages[response.status_code])
                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_BYTES:
                        raise SearchUnavailable("Keenable returned an oversized response.")
    except httpx.TimeoutException:
        raise SearchUnavailable("The Keenable search timed out. Try again later.") from None
    except httpx.HTTPError:
        raise SearchUnavailable("Keenable search is temporarily unavailable.") from None

    try:
        payload = json.loads(body)
    except (ValueError, UnicodeError):
        raise SearchUnavailable("Keenable returned an invalid response.") from None
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise SearchUnavailable("Keenable returned an invalid response.")
    urls = []
    for item in payload["results"][:limit]:
        candidate = item.get("url") if isinstance(item, dict) else None
        if not isinstance(candidate, str):
            continue
        try:
            urls.append(source_url(candidate))
        except ValueError:
            continue
    if payload["results"] and not urls:
        raise SearchUnavailable("Keenable returned no usable source URLs.")
    return urls


def search_connectivity(config):
    try:
        if search(config, "NOAA global atmospheric carbon dioxide trends", 1, timeout=3):
            return True, None
        return False, "Keenable returned no sources for the connectivity check."
    except SearchUnavailable as error:
        return False, str(error)


def excerpt(content, terms):
    words = set(re.findall(r"\b\w{4,}\b", terms.lower()))
    starts = [0] + [match.end() for match in re.finditer(r"[.!?] +", content)]
    best = max(starts, key=lambda start: len(words.intersection(
        re.findall(r"\b\w{4,}\b", content[start:start + MAX_EXCERPT].lower())
    )))
    return content[best:best + MAX_EXCERPT].strip()

