import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from groovehound.db import OWNER_ID, Store
from groovehound.web import create_app
from groovehound.web.csrf import is_cross_site

from .conftest import settings_for


@pytest.mark.parametrize(
    ("headers", "cross_site"),
    [
        ({"sec-fetch-site": "same-origin"}, False),
        ({"sec-fetch-site": "none"}, False),  # typed into the address bar, bookmarks
        ({"sec-fetch-site": "cross-site"}, True),
        ({"sec-fetch-site": "same-site"}, True),  # another subdomain is another app
        ({"origin": "https://hound.example.com", "host": "hound.example.com"}, False),
        ({"origin": "http://192.0.2.1:8080", "host": "192.0.2.1:8080"}, False),
        ({"origin": "http://192.0.2.1:9000", "host": "192.0.2.1:8080"}, True),
        ({"origin": "https://evil.example", "host": "hound.example.com"}, True),
        ({"origin": "null", "host": "hound.example.com"}, True),
        ({}, False),  # curl, scripts: not a browser, so not CSRF
    ],
)
def test_is_cross_site(headers, cross_site):
    assert is_cross_site("POST", headers) is cross_site
    assert is_cross_site("GET", headers) is False


def test_every_post_refuses_other_sites(tmp_path: Path):
    app = create_app(settings_for(tmp_path))
    client = TestClient(app)
    paths = [r.path for r in app.routes if "POST" in (getattr(r, "methods", None) or ())]
    assert "/wishlist" in paths and "/captures" in paths
    for path in paths:
        url = re.sub(r"\{\w+\}", "1", path)
        for headers in ({"Sec-Fetch-Site": "cross-site"}, {"Origin": "http://evil.example"}):
            assert client.post(url, headers=headers).status_code == 403, path


def test_a_refused_post_changes_nothing(tmp_path: Path):
    settings = settings_for(tmp_path)
    client = TestClient(create_app(settings), follow_redirects=False)

    def saved() -> int:
        with Store(settings.database_path) as store:
            return len(store.captures(OWNER_ID))

    form = {"text": "a song"}
    assert client.post("/captures", data=form, headers={"Origin": "null"}).status_code == 403
    assert saved() == 0
    # The app's own pages, over HTTPS and over plain HTTP
    for headers in ({"Sec-Fetch-Site": "same-origin"}, {"Origin": "http://testserver"}):
        assert client.post("/captures", data=form, headers=headers).status_code == 303
    assert saved() >= 1


def test_links_from_other_sites_still_open(tmp_path: Path):
    client = TestClient(create_app(settings_for(tmp_path)))
    assert client.get("/", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200
