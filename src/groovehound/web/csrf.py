"""Refuses requests that another website makes the browser send (CSRF).

There's no login yet, so without this any page open in a browser that can reach Groovehound
could post its forms: follow artists, change the wishlist, start a scan. Ported from
tagdrifter's `web/auth.py`; keep fixes in step.
"""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlsplit

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def is_cross_site(method: str, headers: Mapping[str, str]) -> bool:
    """Whether an unsafe request was sent by a page on another site: by `Sec-Fetch-Site`, which
    browsers send over HTTPS and on localhost, else by `Origin` against `Host`. Clients that
    send neither (curl, scripts) can't be driven by someone else's page, so they're allowed.
    `headers` must look names up case-insensitively or have them in lower case."""
    if method.upper() not in UNSAFE_METHODS:
        return False
    fetch_site = headers.get("sec-fetch-site")
    if fetch_site:
        return fetch_site not in ("same-origin", "none")
    origin = headers.get("origin")
    if origin:
        # Compare host[:port] only: behind a TLS-terminating proxy the app sees http while the
        # browser's Origin says https.
        return (
            origin == "null" or urlsplit(origin).netloc.lower() != headers.get("host", "").lower()
        )
    return False
