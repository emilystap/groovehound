from pathlib import Path

from fastapi.testclient import TestClient

from groovehound import local_search
from groovehound.db import OWNER_ID, Follow, LibraryRelease, Store, WishlistItem
from groovehound.local_search import fold
from groovehound.web import create_app

from .conftest import settings_for
from .test_app import search_app

GORILLAZ = "e21857d5-3256-4547-afb3-4b6ded592596"
RAPP = "0a1b2c3d-0000-4000-8000-000000000a02"
DEMON, PLASTIC, BITE, BRAT = (f"0a1b2c3d-0000-4000-8000-00000000{n:04d}" for n in range(1, 5))


def release(group: str, title: str, artist: str, artist_mbid: str) -> LibraryRelease:
    return LibraryRelease("1" + group[1:], group, (artist_mbid,), title, artist, title, 10)


def setup(store: Store) -> None:
    store.replace_library(
        OWNER_ID,
        [
            release(DEMON, "Demon Days", "Gorillaz", GORILLAZ),
            release(PLASTIC, "Plastic Beach", "Gorillaz", GORILLAZ),
            release(BITE, "BITE ME", "Reneé Rapp", RAPP),
        ],
        "2026-11-01T09:00:00+00:00",
    )
    store.add_to_wishlist(
        OWNER_ID,
        WishlistItem(BRAT, "Brat", "Charli xcx", primary_type="Album", first_release_date="2024"),
    )


def titles(found: local_search.Matches) -> list[str]:
    return [a.title for a in found.albums]


def test_fold_drops_accents_case_and_punctuation():
    assert fold("Reneé  Rapp!") == "renee rapp"
    assert fold("AC/DC") == "ac dc"


def test_words_in_any_order_and_word_starts(tmp_path: Path):
    with Store(tmp_path / "db.sqlite") as store:
        setup(store)
        assert titles(local_search.matches(store, OWNER_ID, "days demon")) == ["Demon Days"]
        assert titles(local_search.matches(store, OWNER_ID, "dem")) == ["Demon Days"]
        assert titles(local_search.matches(store, OWNER_ID, "emon")) == []  # not mid-word
        found = local_search.matches(store, OWNER_ID, "bite me renee rapp")
        assert titles(found) == ["BITE ME"]


def test_artists_and_their_albums(tmp_path: Path):
    with Store(tmp_path / "db.sqlite") as store:
        setup(store)
        found = local_search.matches(store, OWNER_ID, "gorillaz")
    assert [(a.name, a.albums) for a in found.artists] == [("Gorillaz", 2)]
    assert titles(found) == ["Demon Days", "Plastic Beach"]  # by the artist: spread
    assert found.wishlist == ()


def test_title_by_artist_and_the_artist_box(tmp_path: Path):
    with Store(tmp_path / "db.sqlite") as store:
        setup(store)
        assert titles(local_search.matches(store, OWNER_ID, "demon days by gorillaz")) == [
            "Demon Days"
        ]
        boxed = local_search.matches(store, OWNER_ID, "beach", "gor")
        assert titles(boxed) == ["Plastic Beach"]
        assert boxed.artists == ()  # the artist box is for titles
        assert titles(local_search.matches(store, OWNER_ID, "beach", "rapp")) == []


def test_closest_first(tmp_path: Path):
    with Store(tmp_path / "db.sqlite") as store:
        store.replace_library(
            OWNER_ID,
            [
                release(DEMON, "Days of Future Passed", "Moody Blues", RAPP),
                release(PLASTIC, "Days", "Real Estate", GORILLAZ),
                release(BITE, "Happy Days", "Aardvark", GORILLAZ),
            ],
            "2026-11-01T09:00:00+00:00",
        )
        found = local_search.matches(store, OWNER_ID, "days")
    assert titles(found) == ["Days", "Days of Future Passed", "Happy Days"]


def test_wishlist_and_too_little_typed(tmp_path: Path):
    with Store(tmp_path / "db.sqlite") as store:
        setup(store)
        found = local_search.matches(store, OWNER_ID, "charli")
        assert [(a.title, a.detail) for a in found.wishlist] == [("Brat", "Album · 2024")]
        assert not found.library
        short = local_search.matches(store, OWNER_ID, "b ")
        assert not short.searched and not short.any


def test_a_followed_artist_keeps_its_name(tmp_path: Path):
    with Store(tmp_path / "db.sqlite") as store:
        setup(store)
        store.follow(OWNER_ID, Follow(RAPP, "Reneé Rapp", "Rapp, Reneé"))
        found = local_search.matches(store, OWNER_ID, "rene")
    assert [a.name for a in found.artists] == ["Reneé Rapp"]


def test_more_than_shown(tmp_path: Path):
    with Store(tmp_path / "db.sqlite") as store:
        store.replace_library(
            OWNER_ID,
            [
                release(f"0a1b2c3d-0000-4000-8000-00000001{n:04d}", f"Song {n}", "X", RAPP)
                for n in range(local_search.ALBUMS + 2)
            ],
            "2026-11-01T09:00:00+00:00",
        )
        found = local_search.matches(store, OWNER_ID, "song")
    assert len(found.albums) == local_search.ALBUMS and found.more_albums == 2


def test_as_you_type_makes_no_request(tmp_path: Path, monkeypatch):
    opener = search_app(tmp_path, monkeypatch)
    client = TestClient(create_app(settings_for(tmp_path)), follow_redirects=False)
    with Store(settings_for(tmp_path).database_path) as store:
        setup(store)
    part = client.get("/search/local?q=demon", headers={"HX-Request": "true"}).text
    assert 'id="local-matches"' in part and "In your library" in part
    assert f'href="/albums/{DEMON}"' in part and f"/cover/{DEMON}" in part
    boxed = client.get(
        "/search/local?q=beach&artist=gor&box=1", headers={"HX-Request": "true"}
    ).text
    assert "Plastic Beach" in boxed and "Demon Days" not in boxed
    nothing = client.get("/search/local?q=zzz", headers={"HX-Request": "true"}).text
    assert "In your library" not in nothing and 'id="local-matches"' in nothing
    # without HTMX: the search page, typed but not searched
    plain = client.get("/search/local?q=demon")
    assert plain.status_code == 303 and plain.headers["location"] == "/search?q=demon&typed=1"
    assert opener.requests == []


def test_typed_opens_search_with_local_matches_only(tmp_path: Path, monkeypatch):
    opener = search_app(tmp_path, monkeypatch)
    client = TestClient(create_app(settings_for(tmp_path)))
    with Store(settings_for(tmp_path).database_path) as store:
        setup(store)
    page = client.get("/search?q=charli&typed=1").text
    assert "On your wishlist" in page and "Brat" in page
    assert "On MusicBrainz" not in page and "setSelectionRange" in page
    assert 'hx-get="/search/local"' in page
    assert 'class="topsearch"' not in page  # Search has its own bar
    assert opener.requests == []


def test_every_other_page_has_the_bar(tmp_path: Path):
    client = TestClient(create_app(settings_for(tmp_path)))
    for url in ("/", "/library", "/wishlist"):
        page = client.get(url).text
        assert 'class="topsearch"' in page and 'action="/search"' in page
