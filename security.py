"""Small fail-closed helpers for external URLs."""

import urllib.parse
import urllib.request


def safe_urlopen(request: str | urllib.request.Request, *, timeout: float):
    """Open only HTTPS resources with an explicit timeout."""
    url = request if isinstance(request, str) else request.full_url
    if urllib.parse.urlparse(url).scheme.lower() != "https":
        raise ValueError(f"only https URLs are permitted: {url!r}")
    return urllib.request.urlopen(request, timeout=timeout)
