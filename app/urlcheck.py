"""Validation for URLs submitted to the public demo. A open shortener gets abused, so be strict."""
import ipaddress
from urllib.parse import urlsplit

MAX_URL_LENGTH = 2048
BLOCKED_HOSTS = {"localhost", "localhost.localdomain", "0.0.0.0", "metadata.google.internal"}
BLOCKED_SUFFIXES = (".local", ".internal", ".localhost")


class InvalidUrl(ValueError):
    pass


def validate_url(raw: str) -> str:
    url = raw.strip()
    if not url or len(url) > MAX_URL_LENGTH:
        raise InvalidUrl("URL is empty or too long")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise InvalidUrl("Only http and https URLs are allowed")
    if parts.username or parts.password:
        raise InvalidUrl("URLs with credentials are not allowed")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host or "." not in host and not _is_ip(host):
        raise InvalidUrl("URL needs a public host name")
    if host in BLOCKED_HOSTS or host.endswith(BLOCKED_SUFFIXES):
        raise InvalidUrl("This host is not allowed")
    if _is_ip(host):
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            raise InvalidUrl("Private or local addresses are not allowed")
    return url


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True
