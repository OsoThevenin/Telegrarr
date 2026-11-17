# app/arr.py — *arr stack integration: Newznab indexer + SABnzbd download client.
#
# Sonarr/Radarr/Prowlarr add Telegrarr as a Newznab indexer (search Telegram channels
# as "releases") and as a SABnzbd download client (hand grabs to Telegrarr, which
# downloads from Telegram and reports the finished path back for import).
import os
import time
import html
import re
import sqlite3
import secrets
from typing import NamedTuple
from . import db, settings, __version__ as VERSION
from .namer import is_uhd

SAB_VERSION = "4.2.0"        # advertise a modern SABnzbd to the *arr clients
GUID_PREFIX = "telearr-"     # starts the guid of every Newznab item Telegrarr serves


# ── API key (shared with the *arr apps; not a web-session secret) ─────
def apikey() -> str:
    k = settings.get("arr_apikey", "")
    if not k:
        k = secrets.token_hex(16)
        settings.set("arr_apikey", k)
    return k


def regenerate() -> str:
    k = secrets.token_hex(16)
    settings.set("arr_apikey", k)
    return k


def check_key(k) -> bool:
    return bool(k) and secrets.compare_digest(str(k), apikey())


def _parent_cat(kind) -> int:
    return 2000 if kind == "movie" else 5000


def _subcat(kind, quality) -> int:
    uhd = is_uhd(str(quality or ""))
    if kind == "movie":
        return 2045 if uhd else 2040
    return 5045 if uhd else 5040


# ── Newznab indexer ───────────────────────────────────────────────────
def caps_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<caps>'
        f'<server title="Telegrarr" version="{VERSION}"/>'
        '<limits max="100" default="100"/>'
        '<retention days="9999"/>'
        '<searching>'
        # advertise ONLY params we actually honor (advertising ignored params is a
        # spec anti-pattern that can make categorized test searches misbehave)
        '<search available="yes" supportedParams="q"/>'
        '<tv-search available="yes" supportedParams="q,season,ep,tvdbid,tmdbid,imdbid"/>'
        '<movie-search available="yes" supportedParams="q,tmdbid,imdbid"/>'
        '</searching>'
        '<categories>'
        '<category id="2000" name="Movies">'
        '<subcat id="2030" name="Movies/SD"/><subcat id="2040" name="Movies/HD"/><subcat id="2045" name="Movies/UHD"/>'
        '</category>'
        '<category id="5000" name="TV">'
        '<subcat id="5030" name="TV/SD"/><subcat id="5040" name="TV/HD"/><subcat id="5045" name="TV/UHD"/>'
        '</category>'
        '</categories>'
        '</caps>'
    )


def _norm_imdb(imdbid) -> str:
    return "tt" + str(imdbid).strip().lstrip("t")


def _as_int(value) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


# Newznab id param -> the SQL expression it is matched against (fixed strings, never input)
_ID_COLUMNS = {"tvdbid": "ch.tvdb_id",
               "tmdbid": "COALESCE(r.movie_tmdb_id, ch.tmdb_id)",
               "imdbid": "COALESCE(r.movie_imdb_id, ch.imdb_id)"}


def _id_where(tvdbid, tmdbid, imdbid) -> tuple[list[str], list] | None:
    """SQL conditions + args for the Newznab id params given; None when an id can never match."""
    given = {"tvdbid": tvdbid, "tmdbid": tmdbid, "imdbid": imdbid}
    clauses, args = [], []
    for param, raw in given.items():
        if raw in (None, ""):
            continue
        value = _norm_imdb(raw) if param == "imdbid" else _as_int(raw)
        if value is None:
            return None
        clauses.append(f"{_ID_COLUMNS[param]} = ?")
        args.append(value)
    return clauses, args


_SCAN_WINDOW = 2000   # newest releases considered by one search (id filters apply before it)


def _number_matches(wanted: str | int | None, actual: int | None) -> bool:
    """A requested season/ep matches only that number; unnumbered releases never match it."""
    return wanted in (None, "") or (actual is not None and _as_int(wanted) == actual)


def _episode_matches(r: sqlite3.Row, season: str | int | None, ep: str | int | None) -> bool:
    """``ep`` with a season is that season's episode; alone, it is the absolute
    episode number (anime), or the episode of a release that has none."""
    if season not in (None, "") or ep in (None, ""):
        return _number_matches(season, r["season"]) and _number_matches(ep, r["episode"])
    absolute = r["absolute_episode"]
    return _number_matches(ep, absolute if absolute is not None else r["episode"])


_TRAILING_NUMBER = re.compile(r"^(?P<text>.*?)\s*(?<!\S)(?P<number>\d{1,4})$")


def _text_matches(ql: str, r: sqlite3.Row) -> bool:
    """A lowercased ``q`` found in the series name or the release title; a numeric
    last word ("detective conan 525") may instead be the absolute episode number."""
    if not ql:
        return True
    show = (r["imdb_title"] or r["chtitle"] or "").lower()
    title = (r["title"] or "").lower().replace(".", " ")
    if ql in show or ql in title:
        return True
    m = _TRAILING_NUMBER.match(ql)
    if not m or r["absolute_episode"] != int(m.group("number")):
        return False
    text = m.group("text")
    return not text or text in show or text in title


def _is_plain_feed(q, season, ep, tvdbid, tmdbid, imdbid) -> bool:
    """No query, ids or numbers: the RSS feed *arr apps poll for new releases."""
    return all(v in (None, "") for v in (q, season, ep, tvdbid, tmdbid, imdbid))


def _matches_search_type(t: str, kind: str) -> bool:
    if t in ("movie", "moviesearch"):
        return kind == "movie"
    if t in ("tvsearch", "tv-search", "tv"):
        return kind != "movie"
    return True


class SearchPage(NamedTuple):
    """One page of a release search, and how many releases matched in all."""
    releases: list
    offset: int
    total: int


def search(t="search", q="", season=None, ep=None, imdbid=None, limit=100,
           tvdbid=None, tmdbid=None, offset=0) -> SearchPage:
    """Releases matching a Newznab request, ``limit`` of them from ``offset``. The
    plain feed lists the newest added first; searches, by season and episode."""
    offset = max(0, offset or 0)
    id_where = _id_where(tvdbid, tmdbid, imdbid)
    if id_where is None:
        return SearchPage([], offset, 0)
    clauses, args = id_where
    where = " AND ".join(["ch.enabled = 1", *clauses])
    order = ("r.added_at DESC, r.message_id DESC" if _is_plain_feed(q, season, ep, tvdbid, tmdbid, imdbid)
             else "r.season DESC, r.episode DESC, r.added_at DESC")
    with db.conn() as c:
        rows = c.execute(
            f"""SELECT r.*, ch.title AS chtitle, ch.imdb_title, ch.kind, ch.tvdb_id,
                       COALESCE(r.movie_tmdb_id, ch.tmdb_id) AS tmdb_id,
                       COALESCE(r.movie_imdb_id, ch.imdb_id) AS imdb_id
                FROM releases r JOIN channels ch ON ch.id = r.channel_id
                WHERE {where}
                ORDER BY {order}
                LIMIT ?""", (*args, _SCAN_WINDOW)).fetchall()
    ql = (q or "").strip().lower()
    matched = [r for r in rows if _matches_search_type(t, r["kind"] or "tv") and _text_matches(ql, r)
               and _episode_matches(r, season, ep)]
    return SearchPage(matched[offset:offset + limit], offset, len(matched))


def search_releases(t="search", q="", season=None, ep=None, imdbid=None, limit=100,
                    tvdbid=None, tmdbid=None, offset=0) -> list[sqlite3.Row]:
    """The releases of `search`'s page."""
    return search(t, q=q, season=season, ep=ep, imdbid=imdbid, limit=limit,
                  tvdbid=tvdbid, tmdbid=tmdbid, offset=offset).releases


def _id_attrs(r) -> str:
    """Newznab id attrs so Sonarr/Radarr can map a release by id, not by title."""
    keys = r.keys()
    ids = (("tvdbid", r["tvdb_id"] if "tvdb_id" in keys else None),
           ("tmdbid", r["tmdb_id"] if "tmdb_id" in keys else None),
           ("imdb", (r["imdb_id"] or "").removeprefix("tt") if "imdb_id" in keys else None))
    return "".join(f'<newznab:attr name="{name}" value="{html.escape(str(v))}"/>' for name, v in ids if v)


def feed_xml(base: str, releases, *, offset: int = 0, total: int | None = None) -> str:
    key = apikey()
    items = []
    for r in releases:
        parent, sub = _parent_cat(r["kind"]), _subcat(r["kind"], r["quality"])
        dl = html.escape(f"{base}/api/newznab/nzb?id={r['channel_id']}_{r['message_id']}&apikey={key}")
        size = r["size"] or 0
        pub = time.strftime("%a, %d %b %Y %H:%M:%S +0000", time.gmtime(r["added_at"] or time.time()))
        items.append(
            f'<item><title>{html.escape(r["title"] or "Unknown")}</title>'
            f'<guid isPermaLink="false">{GUID_PREFIX}{r["channel_id"]}-{r["message_id"]}</guid>'
            f'<link>{dl}</link><pubDate>{pub}</pubDate>'
            f'<enclosure url="{dl}" length="{size}" type="application/x-nzb"/>'
            f'<category>{parent}</category>'
            f'<newznab:attr name="category" value="{parent}"/>'
            f'<newznab:attr name="category" value="{sub}"/>'
            f'<newznab:attr name="size" value="{size}"/>{_id_attrs(r)}</item>')
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/">'
        '<channel><title>Telegrarr</title><description>Telegram releases</description>'
        f'<newznab:response offset="{offset}" total="{len(items) if total is None else total}"/>'
        f'{"".join(items)}</channel></rss>')


def nzb_xml(channel_id, message_id) -> str:
    ref = f"telearr:{channel_id}:{message_id}"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<nzb xmlns="http://www.newzbin.com/DTD/2003/nzb">'
        f'<head><meta type="telearr">{ref}</meta></head>'
        f'<file poster="telearr@telearr" date="{int(time.time())}" subject="{ref}">'
        '<groups><group>alt.binaries.telearr</group></groups>'
        f'<segments><segment bytes="1" number="1">{ref}@telearr</segment></segments>'
        '</file></nzb>')


def parse_ref(text):
    m = re.search(r"telearr:(\d+):(\d+)", text or "")
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


# ── SABnzbd-compatible download client ────────────────────────────────
# Download ids handed to the *arr ("nzo ids") are built and parsed only here.
NZO_PREFIX = "telearr"
_NZO_RE = re.compile(rf"^{NZO_PREFIX}(\d+)(?:-([1-9]\d*))?$")   # telearr<id>[-<attempt>]


class AttemptRef(NamedTuple):
    """One attempt at a download row: what an nzo id names."""
    download_id: int
    attempt: int


def nzo_id(download_id: int, attempt: int = 0) -> str:
    """The download id Sonarr/Radarr track an attempt at a download row by. The
    first attempt keeps the legacy ``telearr<id>``; later ones add ``-<attempt>``."""
    return f"{NZO_PREFIX}{download_id}" + (f"-{attempt}" if attempt else "")


def parse_nzo(nzo) -> AttemptRef | None:
    """The attempt an nzo id names, or None when it isn't one of ours."""
    m = _NZO_RE.match(str(nzo or "").strip())
    return AttemptRef(int(m.group(1)), int(m.group(2) or 0)) if m else None


def is_current_attempt(download_id: int, attempt: int) -> bool:
    """True when the row exists and ``attempt`` is its latest; an id from an
    earlier attempt must not act on the current one."""
    with db.conn() as c:
        row = c.execute("SELECT 1 FROM downloads WHERE id=? AND attempt=?",
                        (download_id, attempt)).fetchone()
    return row is not None


def hide_from_history(download_id: int, attempt: int) -> bool:
    """Leave a finished row's current attempt out of the history reported to the
    *arr; the row and its files stay. False when the row is missing, not finished,
    or on another attempt."""
    finished = db.FINISHED_STATUSES
    with db.conn() as c:
        cur = c.execute("UPDATE downloads SET arr_hidden=1 "
                        f"WHERE id=? AND attempt=? AND status IN ({db.placeholders(finished)})",
                        (download_id, attempt, *finished))
    return cur.rowcount > 0


def sab_categories():
    return ["*", "tv", "movies", "other"]


def _mb(b):
    return round((b or 0) / 1e6, 2)


def category_for(kind) -> str:
    """SAB category (and *arr download folder) for a channel kind."""
    return "movies" if kind == "movie" else "tv"


def storage_path(save_path) -> str:
    """What SAB reports as a job's storage: the release folder for flat *arr grabs
    (Sonarr/Radarr import the folder), the file itself for library-layout downloads
    (whose folder holds other episodes)."""
    save_path = save_path or ""
    root = os.path.realpath(settings.arr_root())
    if save_path and os.path.commonpath([root, os.path.realpath(save_path)]) == root:
        return os.path.dirname(save_path)
    return save_path


def sab_version():
    return {"version": SAB_VERSION}


def sab_config():
    # Sonarr/Radarr deserialize config.categories into SabnzbdCategory objects,
    # so each entry MUST be an object with at least a "name" (not a bare string).
    cats = [{"name": n, "order": i, "dir": "", "pp": "", "script": "Default",
             "newzbin": "", "priority": 0}
            for i, n in enumerate(sab_categories())]
    return {"config": {
        "misc": {"complete_dir": settings.arr_root(), "pre_check": 0, "history_retention": "",
                 "enable_tv_sorting": 0, "enable_movie_sorting": 0, "enable_date_sorting": 0},
        "categories": cats,
        "sorters": [],
    }}


# A job's row: the download, its source's kind and the indexed Release title (if any).
_JOB_SELECT = """SELECT d.*, ch.kind, rel.title AS release_title FROM downloads d
                 JOIN channels ch ON ch.id = d.channel_id
                 LEFT JOIN releases rel
                   ON rel.channel_id = d.channel_id AND rel.message_id = d.message_id"""


def job_name(r) -> str:
    """The SAB job name: the Release title, as a real SABnzbd names a job after its NZB.

    Sonarr parses it to tie the download to a series, so a bare file basename would not
    do: a flat Grab whose Release was removed keeps its title through its release folder.
    The file's name is only the fallback for library-layout downloads with no Release."""
    return (r["release_title"] or os.path.basename(storage_path(r["save_path"]))
            or r["file_name"] or "")


# the transfer statuses the SABnzbd queue lists, and how it names them
_SAB_QUEUE_STATUS = {"downloading": "Downloading", "queued": "Queued",
                     db.PAUSED_STATUS: "Paused"}


def sab_queue():
    listed = tuple(_SAB_QUEUE_STATUS)
    with db.conn() as c:
        rows = c.execute(f"""{_JOB_SELECT}
                            WHERE d.status IN ({db.placeholders(listed)}) ORDER BY d.id""",
                         listed).fetchall()
    slots = []
    for r in rows:
        size = r["file_size"] or 0
        prog = r["progress"] or 0
        left = size * (1 - prog)
        slots.append({
            "nzo_id": nzo_id(r["id"], r["attempt"]),
            "filename": job_name(r),
            "cat": category_for(r["kind"]),
            "storage": storage_path(r["save_path"]),
            "status": _SAB_QUEUE_STATUS[r["status"]],
            "index": len(slots), "percentage": str(int(prog * 100)),
            "mb": str(_mb(size)), "mbleft": str(_mb(left)),
            "size": f"{size / 1e9:.2f} GB", "sizeleft": f"{left / 1e9:.2f} GB",
            "timeleft": "0:00:00", "priority": "Normal", "missing": 0,
        })
    return {"queue": {"paused": settings.get_bool("paused", False), "slots": slots,
                      "speed": "0", "speedlimit": "0", "noofslots": len(slots),
                      "diskspacetotal1": "1000", "diskspace1": "500"}}


def sab_history():
    """Every finished row the *arr hasn't deleted, newest first.

    Sonarr's ``start``/``limit`` paging (60 rows by default) is deliberately ignored,
    as is any window of our own: a show whose Grabs pile up unimported would
    otherwise push other shows' finished jobs out of sight (#83). The *arr deletes
    the rows it imports, which keeps the list short; rows it never deletes (a manual
    import, a removed series) stay listed."""
    with db.conn() as c:
        rows = c.execute(f"""{_JOB_SELECT}
                             WHERE d.status IN ({db.placeholders(db.HISTORY_STATUSES)})
                               AND d.arr_hidden = 0
                             ORDER BY d.id DESC""",
                         db.HISTORY_STATUSES).fetchall()
    slots = []
    for r in rows:
        ok = r["status"] == "completed"
        storage = storage_path(r["save_path"])
        name = job_name(r)
        slots.append({
            "nzo_id": nzo_id(r["id"], r["attempt"]),
            "name": name, "nzb_name": r["file_name"] or name,
            "category": category_for(r["kind"]),
            "status": "Completed" if ok else "Failed",
            "storage": storage, "path": storage,
            "bytes": r["file_size"] or 0,
            "fail_message": "" if ok else (r["error"] or "failed"),
            "download_time": 0, "postproc_time": 0, "action_line": "",
            "completed": r["finished_at"] or int(time.time()),
        })
    return {"history": {"slots": slots, "noofslots": len(slots)}}
