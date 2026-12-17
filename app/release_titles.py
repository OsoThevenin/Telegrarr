# app/release_titles.py — re-derive already-indexed TV Release titles.
#
# Release titles are stored at scan time. When a TV Channel is remapped, or the
# naming changed since a Release was indexed (the TMDB year once preceded the
# episode tag), its stored titles are renamed to the series name a new Release
# would get now (see `series_titles.series_name`). Only the series part changes:
# the episode tag (E01E02), language and quality tokens are kept, so nothing is
# re-read from Telegram. Movie Releases are left alone.
#
# Releases of an anime series indexed from an episode-only number ("525 - Títol")
# while Sonarr could not translate it, or by a version without absolute numbers, are
# stored as season 1. The same passes (at startup and on a remap, not on a scan) move
# those not grabbed yet to the season and episode Sonarr numbers that absolute episode.
import logging
import re
import sqlite3
from typing import NamedTuple

from . import connect, db, episode_listings, series_titles
from .i18n import message
from .namer import EpisodeNumbers, with_episode_numbers, with_series_title

log = logging.getLogger("release_titles")


class Retitle(NamedTuple):
    """One stored Release title to rename (field order matches the UPDATE)."""
    new_title: str
    channel_id: int
    message_id: int
    old_title: str


def _renamed(channel_id: int, show: str) -> list[Retitle]:
    """Every Release of the Channel whose title changes when named after ``show``."""
    with db.conn() as c:
        rows = c.execute("SELECT message_id, title FROM releases WHERE channel_id=?",
                         (channel_id,)).fetchall()
    changes = (Retitle(with_series_title(r["title"], show), channel_id, r["message_id"], r["title"])
               for r in rows)
    return [ch for ch in changes if ch.new_title != ch.old_title]


def _apply(channel_id: int, show: str) -> int:
    changes = _renamed(channel_id, show)
    if not changes:
        return 0
    with db.conn() as c:
        # a scan may have re-indexed a Release meanwhile: only rename the title we read
        c.executemany("UPDATE releases SET title=? WHERE channel_id=? AND message_id=? AND title=?",
                      changes)
    db.log("INFO", message("event.releases_retitled", count=len(changes), show=show),
           channel_id=channel_id)
    return len(changes)


# where a stored Release keeps its part: its title (S01E525.Part2.CAT…, written while
# Sonarr could not translate it) or its group key (E525P2, from a caption's marker)
_TITLE_PART = re.compile(r"\.Part(\d+)\.")
_KEY_PART = re.compile(r"^E\d+P(\d+)$")


class Renumber(NamedTuple):
    """One season-1 Release moved to its real episode (field order matches the UPDATE)."""
    new_title: str
    season: int
    episode: int
    absolute: int
    channel_id: int
    message_id: int
    old_title: str


def _season_one_ungrabbed(channel_id: int) -> list[sqlite3.Row]:
    """The Channel's season-1 Releases whose channel number may be an absolute one
    (none recorded, or the same; not one keyed by an explicit SxxEyy) that nobody
    grabbed: renaming those is safe. The channel's number is ``parsed_episode`` when
    the resolver moved the Release, else its episode."""
    with db.conn() as c:
        return c.execute(
            """SELECT r.message_id, r.title, r.group_key, r.episode,
                      IFNULL(r.parsed_episode, r.episode) AS channel_episode FROM releases r
               WHERE r.channel_id=? AND r.season=1 AND r.episode IS NOT NULL
                 AND IFNULL(r.absolute_episode, IFNULL(r.parsed_episode, r.episode))
                     = IFNULL(r.parsed_episode, r.episode)
                 AND IFNULL(r.group_key, '') NOT LIKE 'S%'
                 AND NOT EXISTS (SELECT 1 FROM downloads d
                                 WHERE d.channel_id=r.channel_id AND d.message_id=r.message_id)""",
            (channel_id,)).fetchall()


def _stored_part(row: sqlite3.Row) -> int | None:
    """The part a stored Release is (2 of "(2a Part)"), if its title or key says."""
    found = _TITLE_PART.search(row["title"] or "") or _KEY_PART.match(row["group_key"] or "")
    return int(found[1]) if found else None


def _renumbered(channel_id: int, row: sqlite3.Row,
                episodes: list[connect.Episode]) -> Renumber | None:
    """The move of a season-1 Release to the episode Sonarr numbers its channel
    number as absolute <n>, as a scan translates it; None when Sonarr lists no such
    episode or it is where the Release already is."""
    absolute = row["channel_episode"]
    found = episode_listings.by_absolute(episodes, absolute)
    if not found:
        return None
    numbers = EpisodeNumbers(found.season, found.episode, None, absolute, _stored_part(row))
    new_title = with_episode_numbers(row["title"], numbers)
    if (new_title, found.season, found.episode) == (row["title"], 1, row["episode"]):
        return None
    return Renumber(new_title, found.season, found.episode, absolute,
                    channel_id, row["message_id"], row["title"])


async def _renumber(channel) -> int:
    """Move the Channel's ungrabbed episode-only season-1 Releases to the season and
    episode Sonarr gives their absolute number; none while Sonarr can't list them,
    and none for a series Sonarr does not type as anime (same rule as a scan)."""
    tvdb_id = series_titles.series_tvdb_id(channel)
    rows = _season_one_ungrabbed(channel["id"]) if tvdb_id else []
    episodes = await episode_listings.anime_episodes(tvdb_id) if rows else None
    if not episodes:
        return 0
    changes = [ch for ch in (_renumbered(channel["id"], r, episodes) for r in rows) if ch]
    if not changes:
        return 0
    with db.conn() as c:
        c.executemany("""UPDATE releases SET title=?, season=?, episode=?, absolute_episode=?
                         WHERE channel_id=? AND message_id=? AND title=?""", changes)
    db.log("INFO", message("event.releases_renumbered", count=len(changes)),
           channel_id=channel["id"])
    return len(changes)


async def retitle_channel(channel) -> int:
    """Rename a remapped TV Channel's indexed Releases to its current series name,
    falling back without Sonarr (the old titles name the wrong series). Returns how
    many titles changed (0 for a movie Channel)."""
    if not series_titles.is_tv(channel):
        return 0
    renumbered = await _renumber(channel)
    return renumbered + _apply(channel["id"], await series_titles.series_name(channel))


async def _refresh_channel(channel) -> int:
    """Rename a TV Channel's Releases to Sonarr's title; left as they are when Sonarr
    gives none (down, still booting, or without the series), since the fallback
    could undo a correct title."""
    renumbered = await _renumber(channel)
    title = await series_titles.sonarr_title(series_titles.series_tvdb_id(channel))
    return renumbered + (_apply(channel["id"], title) if title else 0)


async def refresh_all() -> int:
    """Retitle every TV Channel's Releases (run at startup; a second run changes
    nothing). Returns how many titles changed."""
    with db.conn() as c:
        # same rule as series_titles.is_tv
        tv_channels = [dict(r) for r in c.execute(
            "SELECT * FROM channels WHERE IFNULL(kind, 'tv') != 'movie'")]
    with episode_listings.scope():
        return sum([await _refresh_channel(ch) for ch in tv_channels])


async def refresh_at_startup() -> None:
    """`refresh_all` as a background startup task: a failure is logged, never raised,
    so it cannot take the app down."""
    try:
        changed = await refresh_all()
    except Exception:
        log.exception("Startup refresh of TV Release titles failed")
        return
    log.info("Startup refresh of TV Release titles: %d changed", changed)
