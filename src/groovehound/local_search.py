"""Local matches as you type (docs/ui-roadmap.md, U6 part 3): what's typed in the search bar,
matched against the library (albums and album artists) and the wishlist, so an album you
already have shows before you'd look it up again.

**No requests**: everything comes from the `library`, `follows` and `wishlist` tables.

Matching ignores case, accents and punctuation ("renee" finds "Reneé", "acdc" doesn't find
"AC/DC" but "ac dc" does), and every word typed must start a word of the title or the artist's
name, in any order ("days demon" finds *Demon Days*; "dem" does too). "Title by artist" (split at
the last " by ", as `search.read` does) or the artist box also match the two apart, so "stand by
me by ben" finds the song's album without "by" having to be in it. Closest matches come first:
the title (or name) exactly, then starting with what's typed, then the words all in the title,
then spread over title and artist.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

from .db import Store
from .follows import NOT_FOLLOWABLE
from .library_artists import names, sort_name
from .search import clean, split_by

MIN_LENGTH = 2  # characters typed (letters and digits) before anything is matched
ALBUMS = 6  # library albums shown at most
ARTISTS = 4  # library artists shown at most
WISHLIST = 6  # wishlist items shown at most

# How close a match is, closest first
EXACT, TOGETHER, STARTS, IN_TITLE, SPREAD = range(5)


@dataclass(frozen=True)
class LocalAlbum:
    """An album in the library, or an item on the wishlist (still to buy)."""

    mbid: str  # release group
    title: str
    artist: str
    detail: str = ""  # wishlist items: "Album · 2024-06-07"


@dataclass(frozen=True)
class LocalArtist:
    """An album artist in the library."""

    mbid: str
    name: str
    albums: int  # release groups of theirs in the library


@dataclass(frozen=True)
class Matches:
    """What matched, closest first, and how many more there were than are shown."""

    text: str  # as matched (cleaned)
    artists: tuple[LocalArtist, ...] = ()
    albums: tuple[LocalAlbum, ...] = ()
    wishlist: tuple[LocalAlbum, ...] = ()
    more_artists: int = 0
    more_albums: int = 0
    more_wishlist: int = 0
    searched: bool = field(default=False)  # enough was typed to match anything

    @property
    def library(self) -> bool:
        return bool(self.artists or self.albums)

    @property
    def any(self) -> bool:
        return bool(self.library or self.wishlist)


def fold(text: str) -> str:
    """`text` as matched: accents dropped, case folded, anything not a letter or digit a space."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()
    return " ".join("".join(c if c.isalnum() else " " for c in plain).split())


def words(text: str) -> tuple[str, ...]:
    return tuple(fold(text).split())


def _has(typed: tuple[str, ...], among: tuple[str, ...]) -> bool:
    """Every word typed starts one of `among`."""
    return all(any(w.startswith(t) for w in among) for t in typed)


@dataclass(frozen=True)
class _Query:
    whole: str  # folded
    typed: tuple[str, ...]  # its words
    title: tuple[str, ...] = ()  # "title by artist" or the artist box, apart
    artist: tuple[str, ...] = ()

    def rank(self, title: str, artist: str = "") -> int | None:
        """How close a title (by an artist) is to what's typed; None if it doesn't match."""
        folded = fold(title)
        title_words, artist_words = tuple(folded.split()), words(artist)
        if self.title and _has(self.title, title_words) and _has(self.artist, artist_words):
            return TOGETHER
        if not self.typed:
            return None
        if folded == self.whole:
            return EXACT
        if folded.startswith(self.whole):
            return STARTS
        if _has(self.typed, title_words):
            return IN_TITLE
        if artist and _has(self.typed, title_words + artist_words):
            return SPREAD
        return None


def query(text: str, artist: str = "") -> _Query | None:
    """What to match `text` by (with `artist`: the artist box's contents); None when there's
    too little typed to match."""
    text, artist = clean(text), clean(artist)
    if artist:  # the artist box: the two apart, only
        if len(fold(text + artist).replace(" ", "")) < MIN_LENGTH:
            return None
        return _Query("", (), words(text), words(artist))
    whole = fold(text)
    if len(whole.replace(" ", "")) < MIN_LENGTH:
        return None
    found = split_by(text)
    title, by = (words(found[0]), words(found[1])) if found else ((), ())
    return _Query(whole, tuple(whole.split()), title, by)


def matches(store: Store, user_id: int, text: str, artist: str = "") -> Matches:
    """What in the user's library and wishlist matches what's typed (`artist`: the artist
    box's contents, if open). No request."""
    text = clean(text)
    q = query(text, artist)
    if q is None:
        return Matches(text)

    albums: dict[str, tuple[int, LocalAlbum]] = {}
    by_artist: dict[str, list] = {}
    for release in store.library(user_id):
        for mbid in dict.fromkeys(release.album_artist_mbids):
            if mbid not in NOT_FOLLOWABLE:
                by_artist.setdefault(mbid, []).append(release)
        group = release.release_group_mbid
        if not group or group in albums:
            continue
        rank = q.rank(release.title, release.artist)
        if rank is not None:
            albums[group] = (rank, LocalAlbum(group, release.title, release.artist))

    followed = {f.artist_mbid: f for f in store.follows(user_id)}
    artists = []
    for mbid, releases in by_artist.items():
        name, sorted_as = names(releases, followed.get(mbid), None)
        rank = q.rank(name) if q.typed else None  # the artist box is for titles by an artist
        if rank is not None:
            owned = len({r.release_group_mbid or r.release_mbid for r in releases})
            artists.append((rank, sorted_as.casefold(), LocalArtist(mbid, name, owned)))
    artists.sort(key=lambda a: (a[0], a[1], a[2].mbid))

    wished = []
    for item in store.wishlist(user_id):
        rank = q.rank(item.title, item.artist_credit)
        if rank is not None:
            detail = " · ".join(p for p in (item.type_label, item.first_release_date) if p)
            wished.append(
                (rank, LocalAlbum(item.release_group_mbid, item.title, item.artist_credit, detail))
            )

    def album_key(ranked: tuple[int, LocalAlbum]) -> tuple:
        rank, album = ranked
        return (rank, sort_name(album.artist).casefold(), album.title.casefold(), album.mbid)

    shown_albums = sorted(albums.values(), key=album_key)
    wished.sort(key=album_key)
    return Matches(
        text=text,
        artists=tuple(a for *_, a in artists[:ARTISTS]),
        albums=tuple(a for _, a in shown_albums[:ALBUMS]),
        wishlist=tuple(a for _, a in wished[:WISHLIST]),
        more_artists=max(len(artists) - ARTISTS, 0),
        more_albums=max(len(shown_albums) - ALBUMS, 0),
        more_wishlist=max(len(wished) - WISHLIST, 0),
        searched=True,
    )
