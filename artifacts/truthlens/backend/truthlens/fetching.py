from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup


MAX_PAGE_BYTES = 1_500_000
MAX_PAGE_TEXT = 30_000
USER_AGENT = "TruthLensResearchPrototype/1.0 (public source verification)"


class UnsafeUrlError(ValueError):
    pass


@dataclass
class PageContent:
    title: str
    text: str
    url: str


def validate_public_url(url: str) -> str:
    parsed = urlsplit(url.strip())
    if parsed.scheme.lower() not in {"http", "https"}:
        raise UnsafeUrlError("Only public HTTP and HTTPS links can be fetched.")
    if not parsed.hostname or parsed.username or parsed.password:
        raise UnsafeUrlError("The link is not a valid public URL.")
    hostname = parsed.hostname.rstrip(".").lower()
    if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(
        (".localhost", ".local", ".internal")
    ):
        raise UnsafeUrlError("Private and local network addresses cannot be fetched.")

    try:
        direct_ip = ipaddress.ip_address(hostname)
        resolved = [direct_ip]
    except ValueError:
        try:
            addresses = socket.getaddrinfo(hostname, parsed.port or 443, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise UnsafeUrlError("The link's host could not be resolved.") from exc
        resolved = [ipaddress.ip_address(item[4][0]) for item in addresses]
    if not resolved or any(not address.is_global for address in resolved):
        raise UnsafeUrlError("Private and local network addresses cannot be fetched.")
    return parsed.geturl()


def fetch_public_page(url: str) -> PageContent | None:
    current_url = validate_public_url(url)
    for redirect_count in range(4):
        response = requests.get(
            current_url,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9"},
            timeout=(4, 8),
            allow_redirects=False,
            stream=True,
        )
        if response.is_redirect:
            location = response.headers.get("location")
            response.close()
            if not location or redirect_count == 3:
                return None
            current_url = validate_public_url(urljoin(current_url, location))
            continue

        try:
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            if "text/html" not in content_type and "text/plain" not in content_type:
                return None
            body = bytearray()
            for chunk in response.iter_content(chunk_size=64 * 1024):
                if not chunk:
                    continue
                body.extend(chunk)
                if len(body) > MAX_PAGE_BYTES:
                    break
            encoding = response.encoding or "utf-8"
            raw_text = bytes(body).decode(encoding, errors="replace")
        finally:
            response.close()

        if "text/plain" in content_type:
            return PageContent(
                title=urlsplit(current_url).hostname or current_url,
                text=raw_text[:MAX_PAGE_TEXT],
                url=current_url,
            )

        soup = BeautifulSoup(raw_text, "html.parser")
        title = ""
        if soup.title and soup.title.get_text(strip=True):
            title = soup.title.get_text(" ", strip=True)
        if not title:
            heading = soup.find("h1")
            title = heading.get_text(" ", strip=True) if heading else ""
        for element in soup(["script", "style", "noscript", "svg", "nav", "footer", "header", "form"]):
            element.decompose()
        text = " ".join(soup.get_text(" ", strip=True).split())
        return PageContent(title=title[:240], text=text[:MAX_PAGE_TEXT], url=current_url)
    return None
