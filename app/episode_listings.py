# app/episode_listings.py — a series' episode list from Sonarr, shared for one scan.
#
# Translating an absolute episode number ("525 - Títol") and resolving a two-part
# episode both need the series' episodes as Sonarr lists them. Only a series Sonarr
# types as anime numbers its episodes absolutely: a standard series' episode-only
# number is a season-1 episode and is never translated. Within a `scope`
# (one scan, one retitle pass) the list is fetched at most once per series, a
# failure included; outside a scope every call asks Sonarr.
import contextlib
import contextvars
import logging
from typing import Iterator, NamedTuple

from . import connect

log = logging.getLogger("episode_listings")

# tvdb id -> its listing, or None when Sonarr could not list it
_scoped: contextvars.ContextVar[dict[int, connect.SeriesListing | None] | None] = \
    contextvars.ContextVar("episode_listings", default=None)


class Translation(NamedTuple):
    season: int
    episode: int


@contextlib.contextmanager
def scope() -> Iterator[None]:
    """Share each series' listing until the block ends (nested scopes share the outer one)."""
    if _scoped.get() is not None:
        yield
        return
    token = _scoped.set({})
    try:
        yield
    finally:
        _scoped.reset(token)


async def _fetch(tvdb_id: int) -> connect.SeriesListing | None:
    try:
        return await connect.sonarr_series_listing(tvdb_id)
    except connect.ArrError as e:
        log.info("Sonarr episode list for TVDB %s unavailable: %s", tvdb_id, e)
        return None


async def _listing(tvdb_id: int) -> connect.SeriesListing | None:
    cache = _scoped.get()
    if cache is None:
        return await _fetch(tvdb_id)
    if tvdb_id not in cache:
        cache[tvdb_id] = await _fetch(tvdb_id)
    return cache[tvdb_id]


async def series_episodes(tvdb_id: int) -> list[connect.Episode] | None:
    """The series' episodes as Sonarr lists them; None when Sonarr is not configured,
    unreachable or failing (empty when Sonarr does not have the series)."""
    listing = await _listing(tvdb_id)
    return listing.episodes if listing else None


async def anime_episodes(tvdb_id: int | None) -> list[connect.Episode] | None:
    """`series_episodes` of a series Sonarr types as anime (numbered absolutely);
    None for any other series, without an id, or when Sonarr can't list it."""
    listing = await _listing(tvdb_id) if tvdb_id else None
    return listing.episodes if listing and listing.anime else None


def by_absolute(episodes: list[connect.Episode], absolute: int) -> Translation | None:
    """The regular episode Sonarr numbers ``absolute``; None when it lists none."""
    found = next((e for e in episodes if e.absolute == absolute and e.season > 0), None)
    return Translation(found.season, found.episode) if found else None


def absolute_of(episodes: list[connect.Episode], season: int, episode: int) -> int | None:
    """Sonarr's absolute number of S``season``E``episode``, if it has one."""
    return next((e.absolute for e in episodes if (e.season, e.episode) == (season, episode)), None)


async def translate(tvdb_id: int | None, absolute: int | None) -> Translation | None:
    """Season and episode of absolute episode ``absolute`` of an anime series; None
    with no id or number, for a series Sonarr does not type as anime, when Sonarr
    can't list it, or lists no such episode."""
    if not tvdb_id or not absolute:
        return None
    episodes = await anime_episodes(tvdb_id)
    return by_absolute(episodes, absolute) if episodes else None
