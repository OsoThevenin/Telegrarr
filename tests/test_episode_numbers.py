"""Episode numbers as the parser reads them and as a release title carries them.

Absolute numbers (anime) reach four digits ("1050 - Títol.mp4"); years and
resolutions must not be taken for one. A title's episode tag is rewritten whole,
absolute number and part included.
"""
import pytest

from app import namer
from app.namer import EpisodeNumbers, with_episode_numbers

TAIL = "CAT.1080p.WEB-DL.x264-TELEGRARR"


# ── four-digit absolute numbers ───────────────────────────────────────
@pytest.mark.parametrize("file_name, episode", [
    ("1050 - Títol.mp4", 1050),
    ("Detectiu Conan 1123 - Un cas.mkv", 1123),
    ("1001_Un_cas_1080p.mp4", 1001),
])
def test_four_digit_bare_number_is_the_episode(file_name, episode):
    info = namer.extract_episode(file_name, bare=True)

    assert (info["season"], info["episode"], info["absolute"]) == (None, episode, episode)


@pytest.mark.parametrize("caption, episode", [
    ("Capítol 1050 - Títol", 1050),
    ("Episodi 1123", 1123),
    ("Ep.1001", 1001),
])
def test_four_digit_episode_word_marker_is_the_episode(caption, episode):
    assert namer.extract_episode(caption)["episode"] == episode


@pytest.mark.parametrize("file_name", [
    "Detectiu Conan 2021.mp4",
    "Detectiu Conan 1999 - Especial.mp4",
    "Detectiu Conan 1080 x264.mp4",
    "Detectiu Conan 2160.mkv",
    "Detectiu Conan 1440.mkv",
])
def test_years_and_resolutions_are_not_bare_episode_numbers(file_name):
    assert namer.extract_episode(file_name, bare=True)["episode"] is None


@pytest.mark.parametrize("caption", ["Capítol 2021", "C1080", "Ep 1440"])
def test_years_and_resolutions_after_an_episode_word_are_not_episodes(caption):
    assert namer.extract_episode(caption)["episode"] is None


def test_four_digit_absolute_number_is_kept_out_of_the_episode_title():
    title = namer.extract_episode_title("", "1050 - Espurnes Blaves.mp4", 0, 1050, bare=True)

    assert title == "Espurnes Blaves"


# ── SxxEyy followed by a number ──────────────────────────────────────
def test_resolution_after_a_compact_season_episode_is_not_an_absolute_number():
    info = namer.extract_episode("Show S0105 720.mp4")

    assert (info["season"], info["episode"], info["absolute"]) == (1, 5, None)


def test_absolute_number_after_a_compact_season_episode_is_kept():
    info = namer.extract_episode("Show S2204 848.mp4")

    assert (info["season"], info["episode"], info["absolute"]) == (22, 4, 848)


# ── rewriting a title's episode tag ──────────────────────────────────
@pytest.mark.parametrize("old_tag", ["S01E525", "S01E525.Part2", "S12E05.525", "S12E05.525.Part2"])
def test_episode_tag_is_rewritten_whole(old_tag):
    title = f"Detective.Conan.{old_tag}.{TAIL}"

    renamed = with_episode_numbers(title, EpisodeNumbers(12, 5, None, 525, 2))

    assert renamed == f"Detective.Conan.S12E05.525.Part2.{TAIL}"


def test_part_and_absolute_are_dropped_when_the_new_numbers_have_none():
    title = f"Detective.Conan.S12E05.525.Part2.{TAIL}"

    assert with_episode_numbers(title, EpisodeNumbers(12, 6)) == f"Detective.Conan.S12E06.{TAIL}"


def test_multi_episode_tag_is_rewritten():
    title = f"Show.S01E01E02.{TAIL}"

    renamed = with_episode_numbers(title, EpisodeNumbers(2, 1, 2, None))

    assert renamed == f"Show.S02E01E02.{TAIL}"


def test_four_digit_absolute_number_is_rewritten():
    title = f"Detective.Conan.S29E10.1050.{TAIL}"

    assert with_episode_numbers(title, EpisodeNumbers(29, 11, None, 1051)) == \
        f"Detective.Conan.S29E11.1051.{TAIL}"


# ── text search with a series name ending in a number ────────────────
def _row(show: str, title: str, absolute: int | None) -> dict:
    return {"imdb_title": show, "chtitle": show, "title": title, "absolute_episode": absolute}


def test_series_name_ending_in_a_number_matches_its_own_releases():
    from app.arr import _text_matches

    row = _row("Mazinger Z 2", f"Mazinger.Z.2.S01E03.{TAIL}", None)

    assert _text_matches("mazinger z 2", row)


def test_series_name_ending_in_a_number_then_an_absolute_number_matches_that_episode():
    from app.arr import _text_matches

    wanted = _row("Mazinger Z 2", f"Mazinger.Z.2.S02E05.30.{TAIL}", 30)
    other = _row("Mazinger Z 2", f"Mazinger.Z.2.S02E06.31.{TAIL}", 31)

    assert _text_matches("mazinger z 2 30", wanted)
    assert not _text_matches("mazinger z 2 30", other)
