# Changelog

## [Unreleased]

### Changed
- The web interface is new, and it is now the one at `/`. Every screen is rebuilt, with
  a command palette on ⌘K / Ctrl+K, a phone drawer, live updates, and addresses for
  each screen and Downloads tab. API, Newznab and SAB paths are unchanged.

### Removed
- The old interface. Old `/ui/...` addresses and `#/channels` bookmarks open the same
  screen, and an installed app moves over by itself and drops the old offline files.

### Fixed
- Anime absolute episode numbers (#117). On a TV Channel mapped to a TVDB series that
  Sonarr types as anime, an episode-only number such as `525 - Títol` (up to four
  digits: `1050 - Títol`) is read as an absolute episode and
  published under the season and episode Sonarr numbers it, keeping the absolute
  number in the title: `Detective.Conan.S12E05.525…`. The `S2204_848` form reads as
  season 22, episode 4, absolute 848 (`S0105 720` is a resolution, not an absolute).
  A standard series' episode-only numbers are left as season-1 episodes. Without a
  mapping, with Sonarr unreachable, or for a number Sonarr doesn't list, the Release
  stays season 1 as before. Sonarr's episode list is fetched once per series per Scan.
- Two-part episodes marked "(1A/2A Part)" or "(I)/(Ii)/(Iii)" get distinct titles
  (`…S12E05.525.Part2…`) when the part resolver can't give each its own episode. A part
  of a translated episode is looked up in Sonarr before TMDB.
- Newznab: `ep` without `season`, and a numeric `q`, match the absolute episode;
  `offset` pages through results (the response reports `offset` and `total`); the
  plain feed lists the newest Releases first.
- Existing season-1 Releases from an episode-only number are moved to their real
  season and episode at startup and when a Channel is remapped, unless already grabbed.
  Releases indexed while Sonarr was unreachable are recovered the same way: on the next
  restart or remap, not on the next Scan.

## 1.2.0 — History fetch, per-transfer pause, and env-based deployment (2026-11-06)

### Added
- History fetch: Telegrarr reads a Channel's older messages by itself, in batches of
  200 about 5 minutes apart, until it reaches the oldest message. A Channel's first
  finished Scan starts it. Batches are held while the
  queue is paused, the flood gate is closed or the daily budget is spent, and skip a
  Channel that is disabled, has scanning off or isn't due that weekday. The cursor
  survives a restart. Films and episodes found this way are offered like polled ones,
  except that a TV Channel keeps one Release per episode from them, the largest; a poll
  still offers a re-upload next to it. In standalone mode they aren't queued: only a
  recovered history queues what it finds. Messages a Scan can't reach, because more
  than it reads arrived while scanning was off, are read the same way. Existing
  Channels start at their next poll.
- Optional external URLs for Radarr and Sonarr (`radarr_external_url`,
  `sonarr_external_url`) for browser links when Telegrarr reaches them by an internal
  hostname. Each Catalog film carries a `radarr_link`, built from the external URL or,
  when unset, the connection URL.
- Per-transfer pause and resume: `POST /api/downloads/{id}/pause` and `/resume`, and
  the `pause` and `resume` actions of `POST /api/downloads/bulk`. A paused transfer
  (new `paused` status, counted in the stats) is held while the rest of the queue
  runs, stays paused across a restart and a global resume, and shows as `Paused` in
  the SABnzbd queue. Pausing an in-flight transfer discards its partial file; resuming
  restarts the file from the beginning under the same download id.
- A scanning switch per Channel, on by default (`scanning`, set with `PATCH
  /api/channels/{id}`). With it off, Telegrarr doesn't read the Channel from Telegram:
  polls skip it, and a manual Scan or a history fetch of it is refused. Its Releases
  stay on offer to Sonarr and Radarr, and Grabs of them still transfer. Failed
  transfers of the Channel are not retried automatically while it is off; a manual
  Retry still works.
- Why not grabbed? `POST /api/channels/{id}/catalog/{tmdb_id}/why-not-grabbed` asks
  Radarr, on the operator's request only, what it thinks of a Catalog film's Releases
  and shows its rejections word for word. A film Radarr would take but is waiting on,
  or already has in its own queue, answers "would accept".
- Channel photos: `GET /api/channels/{id}/photo` serves a Channel's Telegram profile
  photo from a local cache, so showing the grid costs no Telegram reads while the
  cache is fresh. Reads are one at a time and held by the flood gate, the daily budget
  and the scanning switch.
- File details on Catalog films Radarr holds: `file` in
  `GET /api/channels/{id}/catalog/status` reports the file's quality, resolution, codec,
  container, audio and subtitle languages and size.
- The channels API reports each Channel's history fetch as a `history` object (`read`,
  `total_estimate`, `complete`, `next_batch_at`).
- Env vars for TMDB and the *arr connections: `TELEARR_TMDB_KEY`, and
  `TELEARR_PROWLARR_URL`/`_KEY`, `TELEARR_SONARR_URL`/`_KEY` and
  `TELEARR_RADARR_URL`/`_KEY`. A value that is set and not empty wins over the saved
  one. `GET /api/settings` reports each such setting as `<setting>_env_locked`, and
  `PATCH /api/settings` refuses to change it (`err.settings.env_locked`). Keys from env
  are never returned. Nothing changes for deployments that don't set them.
- `PUID` and `PGID` env vars, LinuxServer-style. The container starts as root, aligns
  its app user with them (default 1000:1000), re-owns the data and log directories on
  every start, then runs the app as that user. In the downloads root it re-owns only
  the root itself and its `telegram/` subfolder, each when its owner isn't `PUID`, so
  a shared group and what Sonarr and Radarr keep there stay as they are.
  `0` and non-numeric values stop the container with an error. Compose `user:`
  works as before and skips all of this. A new CI job checks it on a running container.

### Changed
- **Breaking: `TG_API_ID`/`TG_API_HASH`, `PLEX_URL`/`PLEX_TOKEN` and `TELEARR_PROXY` now
  win over the database.** They used to be defaults that a value saved from the UI
  overrode. If you set one of these and later changed the value in the UI, Telegrarr
  now uses the env value: remove the env var, or leave it empty, to keep the saved one.
  A set variable is reported as `<setting>_env_locked` (`tg_api_id`, `tg_api_hash`,
  `plex_url`, `plex_token`, `tg_proxy`), and writes to it are refused with
  `err.settings.env_locked`: `PATCH /api/settings` with a 400, and `POST
  /api/telegram/auth/api` and `POST /api/telegram/proxy` in the `error` field of their
  reply. `TG_API_ID=0`, the value `.env.example` ships, counts as not set.
- `PUID`/`PGID` in `.env` now take effect without `user:` in compose. If yours differ
  from 1000, the next start runs the app as those ids and re-owns `/data` to match.
- `authorize.py` refuses to run as root, as a `docker exec` without `-u telegrarr` now
  would. `docker compose run --rm telegrarr python authorize.py` works as before.
- `deploy.sh` reports a container that never becomes healthy, with its last log lines,
  instead of saying Telegrarr is up.
- Recovering a Channel's history (`POST /api/channels/{id}/backfill`) goes through the
  history fetch's batches instead of a single pass over the whole history.
- Scans respect the flood gate: while it is closed polls read nothing and catch up once
  it opens, and a manual Scan or Scan-all is refused with a 429. A FloodWait met during a
  scan closes the gate for every other Telegram read.

### Removed
- Directory import: the **Import directory** button and command,
  `POST /api/directory/scan` and `POST /api/directory/import`. Real directories link to
  posts inside themselves, so a scan found no channels (#57). See
  `.out-of-scope/directory-import.md`.

### Fixed
- The Newznab/SABnzbd and TMDB API keys no longer reach the container logs. Request
  lines show `apikey=***`, including the key inside the link Sonarr and Radarr send to
  add a download, and outbound requests are no longer logged at INFO. Logs from before
  this version still hold the keys: regenerate any that may have been exposed, the
  Newznab key in Settings (then update it in Sonarr and Radarr) and the TMDB key in the
  TMDB account.
- `PLEX_URL` and `PLEX_TOKEN` reach Plex. Only values saved in the UI used to.
- Proxy credentials can't come back from the API or reach the log: a proxy URL that
  doesn't parse into a host and port shows as `(set)` instead of as written, and a
  failed proxy connection masks them in its error.

## 1.1.1 — Sonarr auto-import, SAB history, and series ids (2026-11-05)

### Fixed
- The series search of a TV Channel accepts a themoviedb.org/tv/… link or an IMDb
  `tt…` id as it's pasted, and a TMDB id on Enter, and maps that series straight
  away (TVDB and IMDb ids are derived as for a search pick); while typing, plain
  digits stay a title, so *1883* is still a title, with a hint that Enter reads
  them as an id. An unknown id, or a film's link, says so. The Review tab's id
  box uses the same parser, so it takes a themoviedb.org/movie/… link too. The
  search a new Channel prefills drops quality and language words ("Naruto
  Shippuden 1080p" searches "Naruto Shippuden"), unless that leaves nothing (a
  show called *Cat*).
- TV Releases are named with Sonarr's own series title for the mapped TVDB id
  (`Example.Show.S05E26…`, `Old.Show.1979.S01E07…` for *Old Show (1979)*), so Sonarr
  matches a Grab by name and imports it automatically. The TMDB premiere year is no
  longer added to TV Release titles. When Sonarr is unreachable, not configured or
  doesn't have the series, the mapped title (then the Channel title) is used, with a
  trailing year such as "(2011)" dropped. Sonarr's title is cached per TVDB id and
  refreshed when the Channel is remapped.
- Already-indexed TV Releases are retitled too: remapping a TV Channel renames its
  Releases after the series it is now mapped to, and a refresh at startup renames
  Releases indexed under the old naming (`Example.Show.2002.S05E26…` becomes
  `Example.Show.S05E26…`). Only the series part changes, so multi-episode tags
  (`E01E02`), language and quality are kept and Telegram is not re-read. Movie
  Releases are not touched. The startup refresh leaves a Channel's titles alone
  while Sonarr gives no title for it, and each retitle is logged to Activity.
- SAB queue and history jobs are named after their Release title (as a real SABnzbd
  names a job after its NZB), not the file name, so Sonarr ties them to the series.
- The movie-channel Catalog lists films in the order they were posted. Rows indexed
  in the same scan could swap places when the scan crossed a second.
- SAB history reports every finished job Sonarr/Radarr hasn't deleted, not just
  the 100 newest. A backlog of unimported Grabs from one Channel no longer hides
  other Channels' finished jobs from Sonarr. Sonarr's `start`/`limit` paging is
  ignored for the same reason.
- System → Updates offers an update only when the latest GitHub release is newer
  than the running version. An older version (v1.0.2 while running v1.1.0), an
  unreadable tag, or a tag inherited from upstream Telearr (v2.1.0–v2.3.3) now reads
  as up to date. Telegrarr's own v2 releases are still offered.
- Every version tag now gets a GitHub Release alongside its image, with notes from
  this changelog, so the latest release always matches the newest version.
  Pre-release tags are marked as pre-releases and are not offered as updates.

## 1.1.0 — Movie-channel Catalog with Download to Radarr (2026-10-28)

### Added
- Each Catalog **Baixar** (accepted or refused by Radarr) is logged to Activity.
- The Catalog gets a search field (accents and case ignored), filter chips with
  whole-channel counts (**Totes**, **Per baixar**, **Baixades**, **Millora qualitat**;
  disabled while Radarr is offline) and paging with **Carrega'n més**.
  `GET /api/channels/{id}/catalog` takes `q`, `filter`, `offset` and `limit`.
- Movie channels' drawers show the channel's **Catalog**: one row per film it offers
  (best release by resolution, then size), with quality, size and language, plus
  "Cal identificar" rows linking to Review. Built from stored data only — opening it
  sends nothing to Telegram. New endpoint `GET /api/channels/{id}/catalog`.
- Catalog rows show what Radarr already has: **Sol·licitada** (in Radarr without a
  file), **Baixada**, or **Baixada · 720p** plus **Millora qualitat** when the channel
  offers a higher resolution (resolution only; the Radarr profile is ignored). The
  list shows first and Radarr's state fills in, from one Radarr movie-list request per
  load. A connection dot shows Radarr's state; when it is unconfigured or unreachable a
  "Radarr no connectat" notice links to Connect. New endpoint
  `GET /api/channels/{id}/catalog/status`.
- Connect: choose the Radarr quality profile and root folder Telegrarr uses when it
  adds a film, picked from Radarr's own lists. Until you pick, Radarr's first profile
  and first root folder are used.
- Catalog rows show the film's poster: Radarr's when Radarr has the film, otherwise
  TMDB's (cached, so reopening a Catalog asks TMDB nothing new); a coloured tile with
  the short title when there is none. Posters load after the list, from
  `GET /api/channels/{id}/catalog/posters`.
- **Baixar** on Catalog rows asks Radarr for the film: a film Radarr lacks is added
  (monitored, the Connect profile and root folder, searching on add); for an
  upgradeable film (**Baixar 1080p**) Radarr only searches again, its settings
  untouched. The row turns **Sol·licitada** at once and stays so after a reload.
  Pressing twice never adds a duplicate. When Radarr refuses, nothing is saved and a
  toast gives Radarr's reason with **Torna-ho a provar**. New endpoint
  `POST /api/channels/{id}/catalog/{tmdb_id}/download`.

### Removed
- Upstream `CODEOWNERS` and `CODE_OF_CONDUCT.md`; `SECURITY.md`, `NOTICE` and the
  issue-template links now point at this repository only.

### Fixed
- A requested quality upgrade stays **Sol·licitada** (with its Baixada quality) after a
  reload and counts under **Baixades**, until Radarr's file reaches the channel's best
  or a newer, still-lower file arrives.
- Opening a Catalog reads Radarr's movie list once: the status brings Radarr's posters,
  and `GET …/catalog/posters?ids=` only asks TMDB for the rest. A malformed Radarr
  movie list now reads as unavailable instead of failing.

## 1.0.2 — Retry, cancel, and series-year matching (2026-10-28)

### Fixed
- Series releases now carry the show's premiere year before the episode tag
  (`Anne.of.Green.Gables.1979.S01E07…`), so Sonarr matches a series whose title
  includes the year (`Anne of Green Gables (1979)`) by name instead of only by id —
  id-matched grabs can't auto-import. Newly mapped channels store the year
  automatically; re-map an existing channel to backfill it.
- Retry (single or bulk) re-queues only failed or cancelled downloads; a queued or
  downloading row is left alone instead of being reset to 0% and losing its Cancel.
  The UI says "Re-queued" only when something was, and bulk Retry reports how many.
- Cancel always stops the task really downloading a row, and the UI says when there
  was nothing to cancel. Bulk Cancel reports how many it stopped.
  A row waiting while downloads are paused can be cancelled too, and stays cancelled
  on Resume.
- A Retry right after a Cancel no longer leaves a row stuck in Queued, and the
  stopping download can't overwrite the new attempt's status.
  If the old transfer hasn't stopped within a minute, the new attempt fails with
  "The previous attempt didn't stop in time; retry later" instead of waiting forever.
- A failed Retry says why (e.g. the Telegram message is gone), and Telegrarr no longer
  asks Telegram before checking the row can be retried.
- A second message for an episode that is already downloading is marked cancelled
  ("Already downloading from another message") instead of staying Queued forever.
- Every re-queue of a failed or cancelled download (Retry, auto-retry, or a Sonarr/
  Radarr re-grab) gets a new download id (`telearr<id>-<attempt>`), so the \*arr
  shows and imports it without a restart. Ids handed out earlier keep working.
- Removing a finished item from history in Sonarr/Radarr hides it from the history
  Telegrarr reports, so the \*arr stops re-sending the delete. The download row and
  its files are kept.

## 1.0.1 — Bare-number episodes (2026-10-27)

### Fixed
- Series files that name the episode only with a bare number after the show name
  (`El Capità Harlock 01 - La bandera pirata de l'espai.mkv`) are published as
  numbered releases (`S01E01`), so Sonarr can match and grab them. The bare number
  is the last fallback and never matches years, `720p`, `x264` or numbers inside
  words. Re-index (backfill) a channel to re-title releases it already indexed.
- An episode-only series release uses season 1, not season 0 (Sonarr's specials).
- An episode found in the file name is kept when the caption has no marker; the
  caption wins only with a better marker (season + episode, or an explicit episode
  marker over a bare number). Bare numbers in captions are never episodes.
- Newznab `tvsearch` with `season=` or `ep=` returns only matching releases and
  leaves out releases without a season or episode. Searches without them still
  list everything.

## 1.0.0 — Telegrarr: Catalan content for the \*arr stack (2026-10-27)

First Telegrarr release. Telegrarr is a fork of
[Wishaal/Telearr](https://github.com/Wishaal/Telearr) v2.3.3 and restarts
versioning at 1.0.0. Changes against upstream v2.3.3:

### Branding and delivery
- User-facing name is **Telegrarr** (web UI, notifications, Newznab caps/feed,
  update check against `OsoThevenin/Telegrarr`). Internal identifiers stay as
  upstream: `TELEARR_*` env vars, the `telearr_sess` cookie, `telearr.db`, module
  names and the `telearr` NZB/nzo prefixes.
- CI publishes a multi-arch (amd64/arm64) image to the public
  `ghcr.io/osothevenin/telegrarr`: `1.0.0`, `1.0` and `latest` on version tags
  after the tests pass, and `main` on manual runs. CI also runs `pip-audit`.
- Compose works out of the box: `.env.example` ships no placeholder host paths
  (media and downloads default to `./media` and `./downloads`), and
  `TELEARR_MEDIA_ROOT` is only needed for standalone mode.
- `authorize.py` ships in the image, uses the service's device fingerprint, and
  exits with a clear message when the Telegram API credentials are missing.
- README in Catalan (`README.ca.md`) and English (`README.md`).

### \*arr mode (the supported path)
- New `operating_mode` setting: `arr` (default) indexes channels for
  Sonarr/Radarr and downloads only what they grab; `standalone` keeps the upstream
  auto-download into the library (unsupported).
- Flat download layout `/downloads/telegram/<tv|movies>/<release name>/<file>`
  (base from `TELEARR_DOWNLOADS_DIR` or Settings, host path `PATH_TO_DOWNLOADS`), so
  Telegrarr, Sonarr and Radarr see the same path and no remote path mapping is
  needed. SABnzbd queue/history report the release folder; categories `tv`/`movies`.
- **Connect page**: save Prowlarr, Sonarr and Radarr URLs and API keys, test them,
  and register Telegrarr as a Newznab indexer (Prowlarr) and SABnzbd download
  client (Sonarr, Radarr) in one click. Idempotent by name. Manual path in
  `docs/CONNECT.md`.

### Identity mapping
- Series channels map to a TVDB id through a TMDB search (Catalan titles first,
  English fallback) or an editable TVDB id; TMDB and IMDb ids are derived. A TMDB
  API key is now required for mapping.
- Newznab caps advertise `tvdbid`, `tmdbid` and `imdbid`; search honours them and
  feed items carry the id attributes.
- **Movie channels**: each message's title and year are matched on TMDB (`ca-ES`,
  then `en-US`). Unconfident matches go to a new **Review** queue where you pick
  the film or discard the message.
- **Directory channels**: scan a channel that posts `t.me` links and import the
  linked series channels in one go, with a suggested TMDB match per channel.

### Catalan parsing and release naming
- Episode markers anywhere in the text: `NxNN`, `T3C13`, `T03E13`,
  `Temporada N` + `Capítol N`, `Cap. N`, `Cap N`, `C13`, `Episodi N`, `Ep. N`, plus
  the English forms; double episodes `1x01-02` and `1x01-1x02`; underscores are
  read as spaces.
- The episode title is the text after the marker; `(1a Part)`/`(2a Part)` is kept
  and resolved to the real episode number from TMDB `ca-ES`, then `en-US`, then
  Sonarr's episode list (accent-insensitive fuzzy match).
- Quality comes from the Telegram video dimensions (SDTV / 720p / 1080p / 2160p),
  with a per-channel fallback quality.
- Per-channel audio language (`cat` default, `es`, `en`, `multi`) is written as a
  `CAT`/`SPA`/`ENG`/`MULTI` token, and the release group is `TELEGRARR`:
  `Show.S03E13.CAT.1080p.WEB-DL.x264-TELEGRARR`,
  `Title.2019.CAT.1080p.WEB-DL.x264-TELEGRARR`.

### Account safety
- Desktop client fingerprint (`TELEARR_TG_DEVICE_MODEL`,
  `TELEARR_TG_SYSTEM_VERSION`, `TELEARR_TG_APP_VERSION`).
- Defaults: 4 senders per file, 2 concurrent files.
- Channel polling has a 15-minute floor (lower values are rejected) plus random
  jitter.
- Optional daily download budget in GB (0 = unlimited) that pauses downloads until
  the next day.
- Global FloodWait gate with exponential back-off and a notification when a single
  wait exceeds 10 minutes.
- Telegrarr no longer joins channels automatically.

### Interface
- Catalan UI by default with an English switch (Settings → Account →
  Appearance). UI strings, API errors, notifications, the Activity log and
  download failure reasons are translated.
- Disk-usage widgets measure the downloads folder in \*arr mode.

### Hardening
- FastAPI bumped so Starlette ≥ 1.3.1 (PYSEC advisories).
- The image runs as non-root UID/GID 1000 by itself (`USER` in the Dockerfile).
- The session cookie reissued after a username change keeps the `Secure` flag.
- API errors no longer echo raw exception text (TMDB, directory import); the
  detail goes to the server log. New endpoints validate their request bodies and
  answer a translated 400 on bad input.

## 2.3.3 — Proxy / VPN support (2026-09-26)
- **Route Telegram through a proxy/VPN** to get past ISP throttling or blocking of
  Telegram data centers (the cause of downloads that stall on one DC while the
  main connection is fine). Configure from Settings → Integrations → Proxy / VPN
  or the `TELEARR_PROXY` env var. Supports `socks5://`, `socks4://`, `http://`
  (via python-socks) and Telegram's own `mtproxy://<secret>@host:port`.
- Saving a proxy reconnects the client through it and reports success/failure; a
  bad or unreachable proxy safely degrades to a direct connection. Credentials
  are never shown back in the UI. Only Telegram traffic is proxied.

## 2.3.2 — Download hang & app-freeze fixes (2026-09-26)
- **Scan no longer freezes the whole app.** File preallocation (and the file
  open) ran synchronously on the single event loop; on a slow/FUSE mount
  (ntfs-3g) zero-filling a multi-GB file blocked every request — including
  `/healthz` — for seconds whenever a scan queued a large download. Preallocation
  now runs in a thread executor.
- **Downloads can no longer stall forever.** Each 1 MB part fetch is bounded by a
  timeout (`PART_TIMEOUT`), and the sender-export ("borrow") to a remote DC is
  bounded too — a hung/desynced sender (seen with DC5) now aborts and falls back
  to the sequential downloader instead of freezing at 0% holding the queue slot.
- **Auto-retry for failed downloads** — a channel's failed grabs are re-queued on
  each scan up to 3 times, so a transient drive/network blip recovers on its own;
  a file already fully on disk is finalized instead of re-downloaded.
- **Non-premium FloodWait handled** — the fast downloader now catches
  `FloodPremiumWaitError` so it stays on the ~10 MB/s fast path instead of
  dropping to the slow sequential fallback.

## 2.3.1 — Download reliability (2026-08-16)
- **Fast downloads no longer crawl or stall.** The parallel downloader caught
  `FloodWaitError` but not Telethon's separate `FloodPremiumWaitError` (the
  "a wait of N seconds is required in non-premium accounts" throttle, which is
  not a subclass). On non-premium accounts that error escaped, killed the fast
  path near the end, and dropped every download to the ~1.4 MB/s sequential
  fallback — which, if interrupted, never finished. The worker now absorbs both
  flood errors (brief pause + retry), so downloads complete on the fast path
  (~10 MB/s).
- **Crash-recovery for finished files.** If a file is already fully on disk
  (e.g. completed but not finalized before a restart, or grabbed by a sibling
  source), `_run_download` finalizes it instead of re-downloading — no more
  rows stuck at "downloading" holding the queue slot.

## 2.3.0 — Multi-source shows, PWA & mobile polish (2026-08-16)

### Multi-source shows
- **Per-show download de-duplication** — several source channels can feed one
  title (shared IMDb mapping). When one channel goes stale and another posts the
  new episode, Telearr no longer re-downloads episodes a sibling source already
  has (dedup spans every channel sharing the mapping).
- **Channels grouped by show** — source channels for one title collapse into a
  single poster card ("N sources"); the detail drawer lists each source with
  per-source enable/edit/remove and Scan/Backfill acting on all sources at once.
- **Downloads grouped by show** — completed items group by library folder, not
  by channel, so a multi-source show is one group.

### PWA & UX polish
- **Dashboard redesign** — the six big equal-weight tiles become a compact stat
  strip, and the page is no longer hollow when idle: new **Up next** (soonest
  scheduled channel scans) and **Recently grabbed** (last downloads) panels.
  Stat tiles are now clickable (Channels/Completed/Failed jump to that view,
  keyboard-accessible).
- **Installable PWA on Android & iOS** — real PNG app icons (192/512 + a 512
  maskable), an `apple-touch-icon`, and a **service worker** (`/sw.js`, root
  scope) that precaches the app shell for offline and serves static assets
  cache-first. Registration is guarded to secure contexts. *(Install/offline
  require HTTPS or localhost; see the README note.)*
- UX: poster-card actions now reveal on hover (visible on touch) instead of
  cluttering every card; the storage donut turns amber past 85% and red only
  past 95% (alarm colour reserved for alarms); the mobile bottom nav is capped
  at five items (Activity stays in the sidebar and ⌘K).

### Security
- **Login throttling** — eight failed attempts from one client inside five
  minutes locks that client out for fifteen. Successful logins reset the
  counter; existing sessions are unaffected. Failures and lockouts are logged.
- **No username enumeration** — an unknown username now costs the same bcrypt
  work as a wrong password, so the two cannot be told apart by timing.
- **`Secure` session cookie** when the request arrives over TLS (directly or
  via `X-Forwarded-Proto`), while plain-HTTP LAN deployments keep working.
- **Security headers** on every response: a strict `Content-Security-Policy`,
  `X-Frame-Options: DENY`, `X-Content-Type-Options`, `Referrer-Policy`,
  `Cross-Origin-Opener-Policy`, and `Permissions-Policy`.
- **Minimum password length raised** from 6 to 12 characters.
- Malformed `chat_id` values return `400` instead of a `500`.
- The admin username defaults to `admin`, and the media root and bind address
  are configured via `TELEARR_MEDIA_ROOT` / `TELEARR_BIND_ADDR` rather than
  being hardcoded to one machine's layout.

### Mobile
- Fixed the System health rows (status badge no longer orphaned onto its own
  line), the dashboard "Active now" idle state (no longer blanked by live
  updates), and list overflow in "Up next" / "Recently grabbed".
- Compact stat tiles and a clearer, more opaque fixed bottom nav; poster-card
  actions move into the detail drawer on touch instead of stacking.

### Account & branding
- **Change username** from Settings → Account (re-issues the session cookie so
  you stay signed in); Settings reorganised into tabs (Account / Downloads /
  Integrations).
- **Structured Activity log** — severity badges, relative times, search, and
  collapse of repeated lines into a single `×N` row.
- Copy-to-clipboard now works over plain-HTTP LAN (legacy fallback).
- New **original logo/icons** (no third-party marks) plus `docs/LEGAL.md`,
  `NOTICE`, TMDB attribution, and not-affiliated disclaimers.

## 2.2.0 — Redesign, System panel & Python 3.14 (2026-08-16)

### System panel
- New **System** area (like Sonarr/Radarr) with four tabs:
  - **Status** — live health checks (Telegram, scanner, disk space, download
    queue, database integrity) plus app/host info (version, Python, platform,
    uptime, DB size, disk, data dir).
  - **Tasks** — per-channel scan schedules with interval, days, last-run and
    next-run times, plus "Scan all now" and per-task run.
  - **Backup** — one-click consistent DB+settings snapshots (SQLite online
    backup API), listed with download/delete; keeps the latest 10.
  - **Updates** — installed version vs the latest GitHub release, with a link to
    the release notes.
- New `app/system.py` module and `/api/system/*` endpoints (auth-guarded;
  backup filenames validated against path traversal).

### Python 3.14 + dependency refresh
- Runtime moved to **Python 3.14-slim**; CI now tests on 3.14 to match.
- Bumped **cryptg** 0.5.0.post0 → 0.5.2 (ships prebuilt cp314 wheels, so the
  AES-NI backend keeps working on 3.14; still compatible with 3.13).
- Dependency bumps: jinja2 3.1.6 (security), python-multipart 0.0.32,
  ruff 0.16, pytest 9.1, pytest-asyncio 1.4; GitHub Actions checkout@v7 /
  setup-python@v7.

### Apple-inspired redesign
- Rebuilt the entire visual language around a precision-editorial **Apple**
  aesthetic: pale-gray/white surfaces, SF Pro typography, a single restrained
  blue accent, signature blue-capsule CTAs, iOS-style toggles, purposeful radii
  (18px cards / 12px controls / 980px pills), and softly restrained depth.
- **Light and dark are both first-class** (system-aware, plus the theme toggle).
- New clean blue app logo/favicon; donut, sparkline, poster grid, hero drawer,
  command palette, and login all reskinned; screenshots recaptured in light mode.

### Telegram
- **In-app sign-in wizard** — connect an account entirely from the browser
  (phone → login code → optional 2FA password); `authorize.py` is no longer needed.
- **Channel picker** — lists the channels/groups the account already follows so you
  pick from a list instead of copying IDs from web Telegram; still accepts
  `@username`, `t.me`, and invite links, joining them automatically.
- **Saved-Messages notifications** — completed downloads are DM'd to your Telegram
  Saved Messages with the poster image and an "Open in Plex" deep link.

### UI
- Installable **PWA** (manifest + icons) with SVG favicon and gradient brand identity.
- **Real-time SSE** live updates (stats, active downloads, speed) — no more polling lag.
- **⌘K command palette** for navigation and actions.
- Dashboard: **storage donut**, animated count-up stats, and a **live download-speed sparkline**.
- Channels are now a **poster library** — TMDB art via a server-side proxy (API key
  never hits the browser) with a keyless IMDb fallback when no TMDB key is set.
- **Hero detail drawer** — full-bleed backdrop, synopsis, rating, and recent
  downloads for the selected title.
- Branded login screen, richer empty states, poster loading shimmer, micro-interactions, per-view page titles, theme-color + safe-area for mobile.
- README now documents every feature and embeds live screenshots (`docs/screenshots/`).

### Fixes
- `reset_client()` now disconnects the old Telethon client before dropping it,
  preventing two live clients sharing one session (`AUTH_KEY_DUPLICATED`).
- Scanner loop re-fetches the client each cycle and tolerates a mid-session
  re-auth (waits instead of crashing), resuming pending downloads once connected.

## 2.1.0 — \*arr integration + open-source scaffolding
Telearr can now plug into the \*arr stack, and the project has proper
open-source project files for external contributors.

### \*arr integration
- **Newznab-compatible indexer** at `http://<host>:8790/api/newznab` — add Telearr
  to Prowlarr/Sonarr/Radarr as a Newznab indexer (categories `5000` = TV,
  `2000` = Movies) and search Telegram channels like a usenet indexer.
- **SABnzbd-compatible download client** on the same host/port — Sonarr/Radarr add
  Telearr as a SABnzbd client; grabs resolve to Telegram messages and download
  through the existing fast pipeline, landing where the \*arr app imports them.
- New `releases` table maps synthetic Newznab release GUIDs back to
  `(channel_id, message_id)` so indexer results and SABnzbd grabs share a stable
  handle.
- API-key auth guards both APIs (managed from the Settings page).
- See `docs/ARR_INTEGRATION.md` for setup and known limitations of this young
  integration.

### Project / open source
- Rebranded to **Telearr** with a rewritten `README.md`.
- Added `LICENSE` (GPL-3.0, matching the \*arr ecosystem).
- Added `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` (Contributor Covenant v2.1), and
  `SECURITY.md`.
- Added `docs/ARCHITECTURE.md` (module map, data-flow diagram, DB schema, \*arr
  design) and `docs/ARR_INTEGRATION.md`.
- Added GitHub Actions CI (`.github/workflows/ci.yml`) running pytest on Python
  3.13, plus issue and pull-request templates.

## 2.0.0 — containerized, hardened, optimized rewrite
Schema/session-compatible with v1 (imported by `deploy.sh`).

### Speed
- cryptg (AES-NI) in the image.
- Parallel multi-sender downloader with preallocation + automatic sequential fallback.
- Right-sized worker/concurrency defaults; all tunable via env.

### Reliability
- Throttled progress writes; WAL auto-checkpoint on boot.
- Added `idx_dl_chan_gk`, `idx_dl_status`, `idx_logs_chan_id`.
- Strong refs on background tasks; crash-resume of interrupted downloads.
- Bounded container logs.

### Security / architecture
- Non-root (`PUID/PGID`); 127.0.0.1 bind by default.
- Secrets in `0600 .env`; pinned deps; multi-stage build.
- Normalizes bare channel ids to `-100…` form on add.

### Features
- 4K/1080p auto-routing by detected quality.
- Targeted Plex refresh; completion webhooks; episode-title cleanup.
- Underscore-separator episode parsing (`Season_15_Episode_1`, `S15_E02`, …).
