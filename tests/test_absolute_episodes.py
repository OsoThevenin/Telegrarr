"""Anime absolute episode numbers are published under their real season and episode.

Long-running series (Detective Conan) reach channels numbered by absolute episode
("525 - Títol.mp4"). On a series channel mapped to TVDB, the number is translated
through Sonarr's episode list (its ``absoluteEpisodeNumber``) and the title keeps
the absolute number: ``Detective.Conan.S12E05.525.CAT…``. Driven over HTTP
(``arr_app``); TMDB and Sonarr are faked at the httpx transport level.
"""
import xml.etree.ElementTree as ET

import pytest

from fake_arr import SONARR_KEY
from fake_tmdb import API_KEY

CHAT = -1001170000001
TMDB_ID, TVDB_ID = 30983, 72454
SERIES_ID = 117
SHOW = "Detective Conan"
TAIL = "CAT.1080p.WEB-DL.x264-TELEGRARR"

# (season, episode, absolute, title) as Sonarr lists them
CONAN_EPISODES = (
    (1, 1, 1, "Roller Coaster Murder Case"),
    (11, 30, 522, "Shinichi's Appearance"),
    (12, 5, 525, "Sparks of Blue Hatred"),
    (22, 4, 848, "A UFO Case"),
)
SPARKS_PART_ONE = "525 - Espurnes Blaves D'odi (1A Part).mp4"
SPARKS_PART_TWO = "525 - Espurnes Blaves D'odi (2A Part).mp4"


def _sonarr_episode(season: int, episode: int, absolute: int | None, title: str) -> dict:
    return {"seriesId": SERIES_ID, "seasonNumber": season, "episodeNumber": episode,
            "absoluteEpisodeNumber": absolute, "title": title}


async def _connect_sonarr(arr_app, arrs, episodes=CONAN_EPISODES, series_type="anime") -> None:
    (await arr_app.http.patch("/api/settings", json={"sonarr_url": "http://sonarr.test:8989",
                                                     "sonarr_key": SONARR_KEY})).raise_for_status()
    arrs.sonarr.series.append({"id": SERIES_ID, "tvdbId": TVDB_ID, "title": SHOW, "seriesType": series_type})
    arrs.sonarr.episodes.extend(_sonarr_episode(*e) for e in episodes)


async def _mapped_channel(arr_app, fake_tmdb) -> dict:
    fake_tmdb.add_series(TMDB_ID, titles={"ca-ES": "El detectiu Conan"}, tvdb_id=TVDB_ID)
    (await arr_app.http.patch("/api/settings", json={"tmdb_key": API_KEY})).raise_for_status()
    arr_app.telegram.add_channel(CHAT, "El detectiu Conan")
    channel = await arr_app.add_channel(CHAT, kind="tv")
    r = await arr_app.http.put(f"/api/channels/{channel['id']}/series", json={"tmdb_id": TMDB_ID})
    return r.raise_for_status().json()


async def _conan_channel(arr_app, fake_tmdb, arrs, episodes=CONAN_EPISODES, series_type="anime") -> dict:
    await _connect_sonarr(arr_app, arrs, episodes, series_type)
    return await _mapped_channel(arr_app, fake_tmdb)


async def _publish(arr_app, channel: dict, *file_names: str) -> None:
    for file_name in file_names:
        arr_app.telegram.post(CHAT, text="", file_name=file_name)
    await arr_app.scan(channel["id"])


async def _titles(arr_app, **params) -> list[str]:
    """Release titles a Newznab request returns, as Sonarr sees them, in feed order."""
    r = await arr_app.http.get("/api/newznab", params={"apikey": arr_app.apikey, **params})
    items = ET.fromstring(r.raise_for_status().text).findall("./channel/item/title")
    return [t.text for t in items]


async def _series_titles(arr_app) -> list[str]:
    return sorted(await _titles(arr_app, t="tvsearch", tvdbid=TVDB_ID))


@pytest.mark.asyncio
async def test_absolute_number_is_published_under_its_real_season_and_episode(arr_app, fake_tmdb, arrs):
    channel = await _conan_channel(arr_app, fake_tmdb, arrs)

    await _publish(arr_app, channel, "525 - Espurnes Blaves.mp4")

    assert await _series_titles(arr_app) == [f"Detective.Conan.S12E05.525.{TAIL}"]


@pytest.mark.asyncio
async def test_underscore_file_name_with_absolute_number_is_translated(arr_app, fake_tmdb, arrs):
    channel = await _conan_channel(arr_app, fake_tmdb, arrs)

    await _publish(arr_app, channel, "522_L'aparença_D'en_Shinichi_1080p.mp4")

    assert await _series_titles(arr_app) == [f"Detective.Conan.S11E30.522.{TAIL}"]


@pytest.mark.asyncio
async def test_channel_season_episode_and_absolute_marker_is_kept(arr_app, fake_tmdb, arrs):
    channel = await _conan_channel(arr_app, fake_tmdb, arrs)

    await _publish(arr_app, channel, "El_detectiu_Conan_S2204_848_Un_cas_d'ovnis.mp4")

    assert await _series_titles(arr_app) == [f"Detective.Conan.S22E04.848.{TAIL}"]


@pytest.mark.asyncio
async def test_two_parts_of_one_absolute_episode_get_distinct_titles(arr_app, fake_tmdb, arrs):
    channel = await _conan_channel(arr_app, fake_tmdb, arrs)

    await _publish(arr_app, channel, SPARKS_PART_ONE, SPARKS_PART_TWO)

    assert await _series_titles(arr_app) == [f"Detective.Conan.S12E05.525.Part1.{TAIL}",
                                             f"Detective.Conan.S12E05.525.Part2.{TAIL}"]


@pytest.mark.asyncio
async def test_roman_part_suffixes_are_parts(arr_app, fake_tmdb, arrs):
    channel = await _conan_channel(arr_app, fake_tmdb, arrs)

    await _publish(arr_app, channel, "525 - Espurnes Blaves D'odi (I).mp4", "525 - Espurnes Blaves D'odi (Ii).mp4")

    assert await _series_titles(arr_app) == [f"Detective.Conan.S12E05.525.Part1.{TAIL}",
                                             f"Detective.Conan.S12E05.525.Part2.{TAIL}"]


@pytest.mark.asyncio
async def test_second_part_follows_sonarr_when_it_lists_the_parts_as_episodes(arr_app, fake_tmdb, arrs):
    split = (*CONAN_EPISODES[:2], (12, 5, 525, "Sparks of Blue Hatred (1)"),
             (12, 6, 526, "Sparks of Blue Hatred (2)"))
    channel = await _conan_channel(arr_app, fake_tmdb, arrs, split)

    await _publish(arr_app, channel, "525 - Sparks of Blue Hatred (2A Part).mp4")

    assert await _series_titles(arr_app) == [f"Detective.Conan.S12E06.526.{TAIL}"]


@pytest.mark.asyncio
async def test_absolute_number_missing_from_sonarr_keeps_season_one(arr_app, fake_tmdb, arrs):
    channel = await _conan_channel(arr_app, fake_tmdb, arrs)

    await _publish(arr_app, channel, "999 - Un episodi futur.mp4")

    assert await _series_titles(arr_app) == [f"Detective.Conan.S01E999.{TAIL}"]


@pytest.mark.asyncio
async def test_sonarr_unreachable_publishes_as_season_one(arr_app, fake_tmdb, arrs):
    channel = await _conan_channel(arr_app, fake_tmdb, arrs)
    arrs.sonarr.fail_status = 503

    await _publish(arr_app, channel, "525 - Espurnes Blaves.mp4")

    titles = await _series_titles(arr_app)
    assert len(titles) == 1 and titles[0].endswith(f".S01E525.{TAIL}")


@pytest.mark.asyncio
async def test_one_scan_lists_the_series_episodes_once(arr_app, fake_tmdb, arrs):
    channel = await _conan_channel(arr_app, fake_tmdb, arrs)

    await _publish(arr_app, channel, "522 - Un.mp4", "525 - Dos.mp4", "848 - Tres.mp4")

    assert sum(1 for r in arrs.sonarr.requests if r.url.path == "/api/v3/episode") == 1


HARLOCK_TMDB_ID, HARLOCK_TVDB_ID = 11700, 71700
HARLOCK_CHAT = -1001170000002


@pytest.mark.asyncio
async def test_short_series_numbered_from_one_publishes_as_before(arr_app, fake_tmdb, arrs):
    (await arr_app.http.patch("/api/settings", json={
        "tmdb_key": API_KEY, "sonarr_url": "http://sonarr.test:8989", "sonarr_key": SONARR_KEY,
    })).raise_for_status()
    arrs.sonarr.series.append({"id": 2, "tvdbId": HARLOCK_TVDB_ID, "title": "Space Pirate Captain Harlock"})
    arrs.sonarr.episodes.append({"seriesId": 2, "seasonNumber": 1, "episodeNumber": 1,
                                 "absoluteEpisodeNumber": 1, "title": "The Pirate Flag"})
    fake_tmdb.add_series(HARLOCK_TMDB_ID, titles={"ca-ES": "El capità Harlock"}, tvdb_id=HARLOCK_TVDB_ID)
    arr_app.telegram.add_channel(HARLOCK_CHAT, "El capità Harlock")
    channel = await arr_app.add_channel(HARLOCK_CHAT, kind="tv")
    (await arr_app.http.put(f"/api/channels/{channel['id']}/series",
                            json={"tmdb_id": HARLOCK_TMDB_ID})).raise_for_status()
    arr_app.telegram.post(HARLOCK_CHAT, text="", file_name="El Capità Harlock 01 - La bandera pirata.mkv")

    await arr_app.scan(channel["id"])

    titles = await _titles(arr_app, t="tvsearch", tvdbid=HARLOCK_TVDB_ID)
    assert titles == [f"Space.Pirate.Captain.Harlock.S01E01.{TAIL}"]


# ── Newznab search ───────────────────────────────────────────────────
async def _conan_releases(arr_app, fake_tmdb, arrs) -> None:
    """Three translated releases, posted in this order: 525 (S12E05), 848 (S22E04), 522 (S11E30)."""
    channel = await _conan_channel(arr_app, fake_tmdb, arrs)
    await _publish(arr_app, channel, "525 - Espurnes Blaves.mp4", "848 - Un cas d'ovnis.mp4",
                   "522 - L'aparença d'en Shinichi.mp4")


@pytest.mark.asyncio
async def test_season_and_episode_search_finds_the_translated_release(arr_app, fake_tmdb, arrs):
    await _conan_releases(arr_app, fake_tmdb, arrs)

    titles = await _titles(arr_app, t="tvsearch", tvdbid=TVDB_ID, season=12, ep=5)

    assert titles == [f"Detective.Conan.S12E05.525.{TAIL}"]


@pytest.mark.asyncio
async def test_episode_search_without_season_matches_the_absolute_number(arr_app, fake_tmdb, arrs):
    await _conan_releases(arr_app, fake_tmdb, arrs)

    titles = await _titles(arr_app, t="tvsearch", tvdbid=TVDB_ID, ep=848)

    assert titles == [f"Detective.Conan.S22E04.848.{TAIL}"]


@pytest.mark.asyncio
async def test_text_search_with_a_number_matches_the_absolute_number(arr_app, fake_tmdb, arrs):
    await _conan_releases(arr_app, fake_tmdb, arrs)

    titles = await _titles(arr_app, t="tvsearch", q="Detective Conan 525")

    assert titles == [f"Detective.Conan.S12E05.525.{TAIL}"]


@pytest.mark.asyncio
async def test_plain_feed_lists_the_newest_releases_first(arr_app, fake_tmdb, arrs):
    await _conan_releases(arr_app, fake_tmdb, arrs)

    titles = await _titles(arr_app, t="tvsearch")

    assert titles == [f"Detective.Conan.S11E30.522.{TAIL}", f"Detective.Conan.S22E04.848.{TAIL}",
                      f"Detective.Conan.S12E05.525.{TAIL}"]


@pytest.mark.asyncio
async def test_offset_pages_through_the_results(arr_app, fake_tmdb, arrs):
    await _conan_releases(arr_app, fake_tmdb, arrs)

    pages = [await _titles(arr_app, t="tvsearch", limit=2, offset=offset) for offset in (0, 2)]

    assert pages == [[f"Detective.Conan.S11E30.522.{TAIL}", f"Detective.Conan.S22E04.848.{TAIL}"],
                     [f"Detective.Conan.S12E05.525.{TAIL}"]]


@pytest.mark.asyncio
async def test_feed_reports_the_offset_and_total(arr_app, fake_tmdb, arrs):
    await _conan_releases(arr_app, fake_tmdb, arrs)

    r = await arr_app.http.get("/api/newznab", params={"apikey": arr_app.apikey, "t": "tvsearch",
                                                       "limit": 2, "offset": 2})

    response = ET.fromstring(r.text).find("./channel/{http://www.newznab.com/DTD/2010/feeds/attributes/}response")
    assert (response.attrib["offset"], response.attrib["total"]) == ("2", "3")


# ── retitling releases stored as season 1 ────────────────────────────
@pytest.mark.asyncio
async def test_release_published_while_sonarr_was_down_is_translated_once_it_is_back(
        arr_app, fake_tmdb, arrs):
    from app import release_titles
    channel = await _conan_channel(arr_app, fake_tmdb, arrs)
    arrs.sonarr.fail_status = 503
    await _publish(arr_app, channel, "525 - Espurnes Blaves.mp4")
    arrs.sonarr.fail_status = None

    await release_titles.refresh_all()

    assert await _series_titles(arr_app) == [f"Detective.Conan.S12E05.525.{TAIL}"]
    assert await _titles(arr_app, t="tvsearch", tvdbid=TVDB_ID, season=12, ep=5) == \
        [f"Detective.Conan.S12E05.525.{TAIL}"]


async def _indexed_before_translation(arr_app, fake_tmdb, arrs, *file_names: str) -> dict:
    """A Conan Channel whose Releases were stored as season 1 by a version without
    absolute numbers (no absolute number kept, title S01E525)."""
    from app import db
    channel = await _conan_channel(arr_app, fake_tmdb, arrs)
    arrs.sonarr.fail_status = 503
    await _publish(arr_app, channel, *file_names)
    arrs.sonarr.fail_status = None
    with db.conn() as c:
        c.execute("UPDATE releases SET absolute_episode=NULL")
    return channel


@pytest.mark.asyncio
async def test_startup_refresh_translates_releases_stored_as_season_one(arr_app, fake_tmdb, arrs):
    from app import release_titles
    await _indexed_before_translation(arr_app, fake_tmdb, arrs, "525 - Espurnes Blaves.mp4",
                                      "848 - Un cas d'ovnis.mp4")

    await release_titles.refresh_all()

    assert await _series_titles(arr_app) == [f"Detective.Conan.S12E05.525.{TAIL}",
                                             f"Detective.Conan.S22E04.848.{TAIL}"]
    assert await _titles(arr_app, t="tvsearch", tvdbid=TVDB_ID, ep=848) == \
        [f"Detective.Conan.S22E04.848.{TAIL}"]


@pytest.mark.asyncio
async def test_running_the_translation_again_changes_nothing(arr_app, fake_tmdb, arrs):
    from app import release_titles
    await _indexed_before_translation(arr_app, fake_tmdb, arrs, "525 - Espurnes Blaves.mp4")
    await release_titles.refresh_all()

    assert await release_titles.refresh_all() == 0


@pytest.mark.asyncio
async def test_a_grabbed_release_keeps_its_title(arr_app, fake_tmdb, arrs):
    from app import release_titles
    await _indexed_before_translation(arr_app, fake_tmdb, arrs, "525 - Espurnes Blaves.mp4")
    feed = (await arr_app.http.get("/api/newznab", params={"t": "tvsearch", "apikey": arr_app.apikey,
                                                           "tvdbid": TVDB_ID})).text
    await arr_app.grab(ET.fromstring(feed).find("./channel/item/enclosure").attrib["url"])

    await release_titles.refresh_all()

    assert await _series_titles(arr_app) == [f"Detective.Conan.S01E525.{TAIL}"]


@pytest.mark.asyncio
async def test_remapping_the_channel_translates_its_releases(arr_app, fake_tmdb, arrs):
    channel = await _indexed_before_translation(arr_app, fake_tmdb, arrs, "525 - Espurnes Blaves.mp4")

    (await arr_app.http.put(f"/api/channels/{channel['id']}/series",
                            json={"tmdb_id": TMDB_ID})).raise_for_status()

    assert await _series_titles(arr_app) == [f"Detective.Conan.S12E05.525.{TAIL}"]


@pytest.mark.asyncio
async def test_retitling_leaves_a_release_named_with_an_explicit_season_one(arr_app, fake_tmdb, arrs):
    from app import release_titles
    channel = await _conan_channel(arr_app, fake_tmdb, arrs)
    await _publish(arr_app, channel, "Detective Conan S01E525.mp4")

    await release_titles.refresh_all()

    assert await _series_titles(arr_app) == [f"Detective.Conan.S01E525.{TAIL}"]


def test_a_number_after_season_and_episode_stays_part_of_the_episode_title():
    from app import namer

    info = namer.extract_episode("Show S03E05 - 12 Monkeys")

    assert (info["season"], info["episode"], info["absolute"]) == (3, 5, None)


# ── review follow-ups (#118) ─────────────────────────────────────────
SPLIT_SPARKS = (*CONAN_EPISODES[:2], (12, 5, 525, "Sparks of Blue Hatred (1)"),
                (12, 6, 526, "Sparks of Blue Hatred (2)"))


@pytest.mark.asyncio
async def test_retitling_gives_the_two_stored_parts_of_an_episode_distinct_titles(arr_app, fake_tmdb, arrs):
    from app import release_titles
    await _indexed_before_translation(arr_app, fake_tmdb, arrs, SPARKS_PART_ONE, SPARKS_PART_TWO)

    await release_titles.refresh_all()

    assert await _series_titles(arr_app) == [f"Detective.Conan.S12E05.525.Part1.{TAIL}",
                                             f"Detective.Conan.S12E05.525.Part2.{TAIL}"]


# a standard (not anime) series whose Sonarr listing has absolute numbers too:
# a channel's "12" is season 1's twelfth episode, never absolute 12 (S02E02)
STANDARD_EPISODES = ((1, 1, 1, "Pilot"), (2, 2, 12, "The Second"))


@pytest.mark.asyncio
async def test_standard_series_episode_numbers_are_not_translated(arr_app, fake_tmdb, arrs):
    channel = await _conan_channel(arr_app, fake_tmdb, arrs, STANDARD_EPISODES, series_type="standard")

    await _publish(arr_app, channel, "12 - Un episodi.mp4")

    assert await _series_titles(arr_app) == [f"Detective.Conan.S01E12.{TAIL}"]


@pytest.mark.asyncio
async def test_retitling_leaves_a_standard_series_season_one_release_alone(arr_app, fake_tmdb, arrs):
    from app import db, release_titles
    channel = await _conan_channel(arr_app, fake_tmdb, arrs, STANDARD_EPISODES, series_type="standard")
    await _publish(arr_app, channel, "12 - Un episodi.mp4")
    with db.conn() as c:
        c.execute("UPDATE releases SET absolute_episode=NULL")

    assert await release_titles.refresh_all() == 0
    assert await _series_titles(arr_app) == [f"Detective.Conan.S01E12.{TAIL}"]


@pytest.mark.asyncio
async def test_four_digit_absolute_number_is_translated(arr_app, fake_tmdb, arrs):
    channel = await _conan_channel(arr_app, fake_tmdb, arrs, (*CONAN_EPISODES, (29, 10, 1050, "Later")))

    await _publish(arr_app, channel, "1050 - Un cas.mp4")

    assert await _series_titles(arr_app) == [f"Detective.Conan.S29E10.1050.{TAIL}"]


@pytest.mark.asyncio
async def test_first_part_with_its_own_episode_carries_no_part_tag(arr_app, fake_tmdb, arrs):
    channel = await _conan_channel(arr_app, fake_tmdb, arrs, SPLIT_SPARKS)

    await _publish(arr_app, channel, "525 - Sparks of Blue Hatred (1A Part).mp4")

    assert await _series_titles(arr_app) == [f"Detective.Conan.S12E05.525.{TAIL}"]


@pytest.mark.asyncio
async def test_translated_part_follows_sonarr_before_tmdb(arr_app, fake_tmdb, arrs):
    channel = await _conan_channel(arr_app, fake_tmdb, arrs, SPLIT_SPARKS)
    # TMDB splits its seasons differently: the same parts are its S12E07/E08
    fake_tmdb.add_season(TMDB_ID, 12, {7: {"en-US": "Sparks of Blue Hatred (1)"},
                                       8: {"en-US": "Sparks of Blue Hatred (2)"}})

    await _publish(arr_app, channel, "525 - Sparks of Blue Hatred (2A Part).mp4")

    assert await _series_titles(arr_app) == [f"Detective.Conan.S12E06.526.{TAIL}"]


async def _rescan(arr_app, channel: dict) -> None:
    """Read the channel's messages again, as a history re-read does."""
    from app import db
    with db.conn() as c:
        c.execute("UPDATE channels SET last_message_id=0, last_scanned_at=NULL WHERE id=?", (channel["id"],))
    await arr_app.scan(channel["id"])


def _group_keys() -> list[str]:
    from app import db
    with db.conn() as c:
        return sorted(r["group_key"] for r in c.execute("SELECT group_key FROM releases"))


@pytest.mark.asyncio
async def test_reindexing_a_release_updates_its_stored_group_key(arr_app, fake_tmdb, arrs):
    from app import db
    channel = await _conan_channel(arr_app, fake_tmdb, arrs)
    arr_app.telegram.post(CHAT, text="Capítol 525 (2a Part)", file_name="a.mp4")
    await arr_app.scan(channel["id"])
    with db.conn() as c:   # as a version without parts in group keys stored it
        c.execute("UPDATE releases SET group_key='E525'")

    await _rescan(arr_app, channel)

    assert _group_keys() == ["E525P2"]


@pytest.mark.asyncio
async def test_retitling_takes_the_channels_number_of_a_moved_part_as_the_absolute(arr_app, fake_tmdb, arrs):
    from app import db, release_titles
    await _indexed_before_translation(arr_app, fake_tmdb, arrs, "525 - Espurnes Blaves.mp4")
    with db.conn() as c:   # the old resolver moved it to S01E526
        c.execute("UPDATE releases SET episode=526, parsed_episode=525, "
                  "title=REPLACE(title, 'S01E525', 'S01E526')")

    await release_titles.refresh_all()

    assert await _series_titles(arr_app) == [f"Detective.Conan.S12E05.525.{TAIL}"]
