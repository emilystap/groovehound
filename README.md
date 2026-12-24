# Groovehound

A self-hosted companion for people who keep their own music library:

- **Wishlist**: heard something great out in the wild? Look it up on MusicBrainz, save it, and
  find it later with links to buy it (Bandcamp, Qobuz, ...).
- **Follow artists**: new releases from the artists you follow, on the home page.
- **Discover**: artist and release suggestions from ListenBrainz: albums it recommends that
  you haven't played or don't have, and the albums on the playlists it makes for you.
- **Library**: knows what's already in your music folder, from the MusicBrainz tags Picard
  writes (read-only; it never changes a file), so albums you have are marked *In your library*
  and a wishlist item you've since got is offered as bought. Their covers come from your files
  (`cover.jpg` and the like, or the art embedded in them) before the Cover Art Archive.
- **Rediscover**: with your ListenBrainz listens, albums from your library to put on next:
  never played, not played lately, and new ones from the artists you play most.

Status: early scaffolding. See [docs/roadmap.md](docs/roadmap.md) for the plan.

## A good MetaBrainz citizen

Groovehound runs on MusicBrainz and ListenBrainz data, both run by the non-profit MetaBrainz
Foundation. It keeps well inside their API rules: at most one request every 1.5 seconds to
each, a User-Agent naming your contact address, backing off when asked, no fixed-time
background jobs, and caching everything it fetches. The details are in the roadmap's
"Ground rules". If you use MusicBrainz data heavily, consider
[supporting MetaBrainz](https://metabrainz.org/donate).

## Running

```powershell
uv sync
Copy-Item config.example.toml config.toml   # then set [brainz] contact
uv run groovehound serve                    # http://127.0.0.1:8080
```

Or with Docker: see `compose.yaml`.

To tell Groovehound what you already have, point `[library] path` (or `GROOVEHOUND_LIBRARY`) at
your music folder, mounted read-only in Docker. It reads the *MusicBrainz Album Id* and
*Release Group Id* tags Picard writes; untagged files are listed on the Library tab's Scan page, not
guessed at. Scans run on their own every few hours, or now with *Rescan* or
`uv run groovehound scan`.

A new follow is for albums and EPs; set `[follows] types` (or `GROOVEHOUND_FOLLOW_TYPES`) to
start with others, e.g. `["album", "ep", "single"]`. Each follow can be changed on its artist
page.

### Who can use it

There's no login yet: anyone who can reach Groovehound can use it, so keep it on your own network.
Changes sent by other websites open in your browser are refused (CSRF protection). Behind a
reverse proxy, pass the original `Host` header on (Caddy and Traefik do by default).

### On your phone

Served over HTTPS (behind a reverse proxy, with root-relative URLs throughout), Groovehound can
be installed as an app: in Chrome on Android, open it and choose *Install app* (or *Add to
Home screen*) from the menu. It then opens in its own window, without the browser bar, and
shows up in Android's share sheet: share a song from Pixel's *Now Playing* history to get a
song search filled in. Chrome
only offers this over HTTPS or on `localhost`, and there is no offline mode: it needs the
server.

## Development

```powershell
uv run pytest
uv run ruff check . ; uv run ruff format .
```

Tests never touch the network: `tests/conftest.py` blocks it, and clients take a fake opener.
