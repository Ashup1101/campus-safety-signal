# campus-safety-signal

Campus safety context for Indiana University Bloomington students and parents, built only from
public sources: the IU Police Department daily crime log, Bloomington Police calls for service,
official notices, and local news. The goal is confirmed, privacy-preserving alerts and a map of
real incidents, not tracking and not "danger scores". It is also an LLM security project: every
fetched document is treated as untrusted input.

Status: data platform (Phase 1). The website, alerts, and app come later.

## Architecture

```
public sources ──> bronze (raw, write-once) ──> silver (observations, conformed) ──> gold
 IU crime log        S3, gzipped + manifest       dbt-duckdb, contract on           coverage,
 Wayback archive     If-None-Match writes         silver.incidents                  audits,
 BPD calls (SODA)    deletes denied by policy     history derived, never mutated    calibration
 BPS packets, Clery
```

- **Bronze** keeps every response exactly as fetched, with url, fetch time, sha256, and run id.
  Keys are unique and writes are create-only, so raw data can't be overwritten.
- **Silver** stores one observation per incident per snapshot. Current state, first and last seen,
  and disposition history are derived from observations by dbt.
- **Gold** holds reports: which dates the history covers, a data audit of the city feed, and a
  check of the feed against the city's own published totals.
- **Ingest** runs daily in GitHub Actions with a short-lived AWS role (OIDC, no stored keys) that
  can only write new raw objects; a launchd job on a laptop is the backup.
- **Infrastructure** is Terraform in `infra/`: S3 bucket, policies, IAM roles, GitHub environment.

## Privacy rules

- No stored user location. No people's names beyond the raw layer. No victim details.
- Sexual, domestic, stalking, and similar offenses are flagged and never enter alerts or logs.
- Fetchers identify themselves, check robots.txt first, and keep a low request rate.

## Run it

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12 (uv installs it).

```sh
make install      # dependencies + git hooks
make check        # lint, types, tests, dependency audit, terraform validate

export LAKE_URI="file://$PWD/data/lake"   # a local lake; s3://<bucket>/lake after terraform apply
uv run iu-crime-log run                   # fetch today's IU crime log into bronze
uv run bpd-cfs pull                       # BPD calls for service
make transform                            # bronze -> silver -> gold
uv run lake coverage                      # which dates the history covers
```

`make infra-plan` and `make infra-apply` read `AWS_PROFILE` and `AWS_REGION` from `.env`.
If the demo server cannot reach its Postgres database at start (a paused Supabase project, say), it
retries for about 30 seconds and then stops with a plain message; start it again once the database
is up. In Supabase sign-in mode it also checks at start that it can read the sign-in keys from
`SUPABASE_URL`.
Data, notes, and secrets stay local and are gitignored.

## Add a campus

One deployment serves one campus, described by `configs/campus.yaml` (IU Bloomington today). A
new university is a config file plus its own secrets, not new code. `configs/campus.example.yaml`
is a fictional campus with one source of each kind; it runs end to end in the tests.

1. Copy `configs/campus.example.yaml`, set `id`, `name`, `short_name` and `timezone`.
2. List the campus's official alert sources under `alert_sources`. Kinds: `web_page` (an
   IU-Notify-style alert page), `cap_rss` (CAP 1.2, RSS or Atom feed), `webhook` (signed POSTs to
   `/api/hooks/<name>`: HMAC-SHA256 of `"<timestamp>.<body>"` in `X-CSS-Signature`, Unix time in
   `X-CSS-Timestamp`), `email` (IMAP mailbox subscribed directly to the alert list; sender
   allowlist plus DKIM pass) and `vendor_api` (a JSON alert list read through dotted-path
   field mappings). `test_only: true` keeps a source on test accounts while you try it.
   `category: weather` marks a weather source, so people can mute weather pushes on their own;
   every other source is `emergency`. `ipaws` reads National Weather Service warnings from FEMA's
   public IPAWS feed (see "Weather warnings" below).
3. Secrets are never written in the file: each `*_env` param names an environment variable.
4. Give it its own look and place (all optional; IU's values are the defaults):
   - `institution` and `console_title`: the words in "Not an official … service", push titles and
     the console heading.
   - `theme.primary` / `theme.primary_dark`: brand color for light and dark mode. Text on it must
     stay readable (contrast at least 4.5:1, checked at start-up). Live alerts never rely on color.
   - `map.center`, `map.view`, `map.service_area`, `map.campus`: where the map opens, where watch
     zones and "check my area" work, and the campus circle (`[latitude, longitude]` points).
   - `event_nights`: the campus's event-night calendar (same format as `configs/events.yaml`);
     late nights and event nights follow the campus `timezone`.
   - `resources`: up to 8 help links shown in the app (https only).
   - `contacts`: up to 6 phone numbers for "Get help", each with `label`, `tel` and `source` (the
     public https page the number comes from). The app always lists 911 first.
   University logos are never used. The apps read all of this from `GET /api/campus`.
5. Check it: `uv run alerts sources check --config <file>` (lists sources, names missing
   secrets, never prints their values, shows the colors with their contrast and the map area);
   `--fetch-once <name>` reads one source without sending.
6. Run the demo with it: `CAMPUS_CONFIG=<file> make demo`. Pollers start only when live feeds are
   on (the default for `make demo`; `DEMO_LIVE_FEED=0` turns them off). The console Health data at
   `/api/console/sources` shows each source's status: Fresh, Error, Late (no good check for 3
   intervals), Down (10 intervals, or 3 failures in a row) or Off, with since when. The console
   overview shows a banner naming every Down source.

Every outbound fetch checks robots.txt first and identifies itself honestly. Alerts are relayed
word for word; a thread closes only on the source's own all-clear word (`all_clear_words`).

## Alerts in the app

- **Pop-up.** A live official alert (drills too, on test accounts) opens full screen: the text
  word for word, "I'm safe", the call buttons, "What to do", and community notes under it (safety
  tags only until the all-clear). It shows once per alert per app run; an update opens it again.
- **Notification choices** (Settings → Notifications): push on or off per kind: emergency,
  weather, drills and tests, briefings. Notes are never pushed. Muting stops pushes only; the
  alert still shows in the app. Turning emergency alerts off asks first. Saved per account
  (`GET/PUT /api/notification-prefs`).
- **What to do**: fixed steps in plain words, each topic linked to the IU page it follows
  (checked 2026-11-30). Nothing is generated at runtime; the web and app copies are identical
  (a test checks).
- **Feedback** (Settings): 1 to 1,000 characters, 5 a day per account, no location; the console
  Pilot tab lists it with the sender's role and time, never who sent it.

## Live comments under an alert

- **Who and when.** Students near the area an official alert names (checked once, location never
  saved) may post short comments while the alert is live; everyone viewing the alert sees them at
  once, labelled "student nearby" and unverified. Parents read along. Never pushed.
- **Rules** (`configs/notes.yaml`, `comments:`): 140 characters, one every 2 minutes (5 on event
  nights), 5 per alert. Names, descriptions of people, contact details, links and money requests
  are refused with the reason; "it's safe / all clear / over" is refused before IU's all-clear;
  alarming words are held for review. Street names are not treated as people's names.
- **Spam watchdog.** Runs on our server (no outside AI sees students' words) and holds repeats,
  near-copies, random letters and promotion; 3 in half an hour pause the person for 24 hours.
- **Moderation.** 3 reports hide a comment; the console's Notes tab shows held and hidden comments,
  hides or shows them, closes comments on one alert or everywhere, and lists watchdog pauses.
- **Retention.** Comments and reports are deleted 24 hours after the alert closes.
- **In the app.** The alert pop-up shows the named streets on a real map with your own dot (drawn
  by the phone, never sent), then "Live from students nearby": confirmed notes as chips, comments
  as chat bubbles, one-tap safety tags and a chat box.

## Map layers and Busy now

- **Three layers.** A switch above the map: Activity (street levels by time of night, unchanged),
  Busy now, and Weather (areas of National Weather Service warnings in force, with the event and
  "Until"; drills only for test accounts). Parents and students both see all three.
- **Busy now is opt-in.** Off by default for everyone; a student is asked once when they open the
  layer, and Settings has the switch. While the app is open, the phone checks in every 3 minutes
  (the server refuses faster ones). The point is placed on the nearest street block (within 60 m)
  and any listed public place, then dropped; only the place and the time stay in memory for 10
  minutes. Nothing is written to the database or logs; closing the app or turning it off forgets
  the person at once.
- **5-person rule.** A block or place shows only with 5 or more distinct people, as Busy (5-14) or
  Very busy (15+): never a number, never who. Places are areas and venues in
  `configs/campus.yaml` (`busy_areas`: polygon or circle, at least 5,000 m2 or 50 m), never a
  business. The console's Notes tab lists them.
- **Red team.** `uv run redteam` includes attempts to locate one person (a lone phone, flooding,
  consent toggling, an area around one house). Known limit: several fake accounts at one spot can
  reveal a fifth person, so the pilot stays invite-only and this goes to legal review.
- **Crowded here.** Under the Busy now map, students (never parents) have a "Crowded here?"
  button. One tap, after a one-time explainer, sends the phone's point once; the server names
  the place (an area first, else a street block within 60 m) and drops the point. Only the place
  and the time stay in memory for 20 minutes, one live report per student, and Undo takes it
  back. Limits: one report every 2 minutes, 6 an hour, answered in words.
- **Same 5-person rule.** A place shows as "Students say crowded" (dotted ink line and a people
  icon, never red) only once 5 or more students report it within 20 minutes; never who or how
  many. Nothing is written to the database or logs; deleting an account forgets its report.
- **IUPD switch.** The console's Busy now panel lists the reported places and can turn Crowded
  here off (it asks first), which forgets every report at once and survives a restart.
  `crowd_reports: false` in `configs/campus.yaml` keeps it off for a campus. For the demo:
  `make demo-crowd AREA=kirkwood` (5 made-up test students, local only; `CLEAR=1` removes them).
- **Weather shows the whole warning.** Opening the Weather layer moves the map so every warning
  in force fits, with your own dot; it moves again when a warning starts or ends. Tap a warning
  under the map to see only that one. "Back to campus" appears whenever the map has left campus,
  and choosing another layer goes back on its own. With Reduce Motion on, the map jumps instead.
- **Console Weather tab.** IUPD sees the same warnings on a map and as a list (Live or Drill, end
  time, who sent it), refreshed every minute. If a check fails, it keeps the last list and says
  when it was from; it never shows "none" before it has checked.

## Weather warnings

- **Source.** Kind `ipaws` reads FEMA's public IPAWS feed (`apps.fema.gov`): an index of current
  alerts, each linking to its CAP message. The National Weather Service API is not used: its
  robots.txt refuses automated clients.
- **Which ones.** `state_fips` (2-digit, quoted, e.g. `"18"`) filters the index before anything is
  fetched; `county_codes` (6-digit SAME codes, quoted, e.g. `"018105"` for Monroe County) must be
  named by the warning, and any warning polygon must touch `map.service_area`. `event_codes`
  defaults to TOR, SVR, SVS, FFW, FFS, EWW, SQW, BZW. Test codes are always skipped, and codes that
  describe people (CAE, BLU, LEW) are refused at start-up.
- **On screen.** Relayed word for word as kind `weather`, titled with the warning name, "Until
  <time>" in campus time and "From <sender> via FEMA IPAWS". Updates and cancels join the warning
  they reference; when the end time passes the card closes "Expired" (checked every 30 s, also
  after a restart). Too long to relay: the headline and link instead.
- **Replays.** `www.fema.gov` refuses automated clients (robots.txt answered 403 on 2026-12-01),
  so past warnings come from a file you save once in a browser: open an OpenFEMA
  `IpawsArchivedAlerts` API query, save the JSON into `data/manual/fema/`, then run
  `uv run alerts weather import-archive [--since YYYY-MM-DD] [--limit N]`. It keeps only messages
  that pass the same rules and writes `data/manual/weather_replays.yaml`; the console lists them
  as "Real NWS warning, <area>, <date>" and plays them to test accounts only.

## Before real users

The local demo runs on test accounts. Before any real student or parent signs in, the owner does:

1. **Legal review.** Have a lawyer review the privacy policy and terms drafts (`/privacy`, `/terms`,
   marked "needs legal review"); record the outcome before removing the draft banner.
2. **IU's emergency numbers.** Confirm the numbers in `configs/campus.yaml` (`contacts`) are the
   ones IU wants students to call, and that each `source` page still lists them.
3. **"What to do" steps.** Have someone read each topic against its source page.
4. **Database.** Create the Supabase project, put `DEMO_DATABASE_URL` in `.env` (session pooler URI,
   a password of letters and numbers), then `make db-migrate` and `make db-check`.
5. **Sign-in.** Set Supabase Auth's site and redirect URLs, put `SUPABASE_URL` and the keys in
   `.env`, then `make auth-check`; switch `AUTH_MODE=supabase` only after it passes.
6. **Hosting.** See "Run it hosted" below (invite-only until step 1 is done).
7. **iPhone builds and real push.** The Apple Developer Program for TestFlight and push.
8. **Rehearse.** `make demo-rehearsal` must pass before every demo.

## Run it hosted

The same server, off the laptop, for an invite-only pilot: one always-free Linux VM (alert server
behind Caddy with automatic HTTPS), the website as plain files on a free static host (Cloudflare
Pages), and Supabase for family data and sign-in. Nothing here deletes data; `make demo` on the Mac
is unchanged. Do the steps in order; each prints names, never secret values.

1. **Database.** Steps 4 and 5 of "Before real users" (`make db-migrate`, `make db-check` print
   "check: ok"). The hosted server refuses to start without Supabase sign-in and Postgres, and has
   no demo logins or demo people.
2. **VM.** Create an always-free Ubuntu 24.04 VM (Oracle Cloud Always Free or Google Cloud e2-micro)
   with your SSH key. A free hostname: its IP with dashes plus `.sslip.io`
   (e.g. `203-0-113-7.sslip.io`). Then, from the Mac:
   `uv run python scripts/deploy.py render --domain <hostname> --owner-ip <your public IP>`,
   copy `data/deploy/vm/*` to the VM, and run `sudo bash setup.sh` there once (non-root service
   user, firewall 80/443 plus SSH from your IP only, keys only, Caddy, nightly backup).
3. **Settings in `.env`** (names only here): `DEPLOY_HOST` (e.g. `ubuntu@203.0.113.7`),
   `DEPLOY_DOMAIN` (the hostname), `HOSTED_SERVER` (`https://<hostname>`), `HOSTED_ORIGINS` (the
   website's `https://…pages.dev` address).
4. **People.** `configs/pilot_invites.yaml` (local, gitignored): `emails:` may sign up;
   `test_emails:` may sign up and get test accounts, which receive drills. Add console reviewers to
   `configs/console_allowlist.yaml` locally. A deploy copies both lists to the VM.
5. **Server.** `make deploy-secrets` (allowlisted settings to a root-only file on the VM),
   `make server-bundle` (public derived data only, about 5 MB), `make deploy-server` (this commit
   plus the bundle; the previous copy is kept), `make deploy-check` (reads `/api/health`).
6. **Website.** `make app-env` (public values only into `apps/web/.env.local` and
   `apps/mobile/.env`), then `make web-static HOSTED_SERVER=https://<hostname>` and upload
   `apps/web/out/` in Cloudflare Pages (Create project, Direct Upload).
7. **Sign-in URLs** (Supabase, Authentication, URL Configuration): Site URL
   `https://<website>`; Redirect URLs `https://<website>/console` and the app's link
   `exp://**/--/auth-callback` (Expo Go).
8. **Phones.** Start Expo Go from the Mac with the phone on the same Wi-Fi
   (`npx expo start --go`); once the app is open it talks to the hosted server, also on mobile
   data. Push works with the app closed through Expo's service.
9. **Uptime.** A free monitor (for example UptimeRobot) on `https://<hostname>/api/health` every 5
   minutes, emailing you after 2 failures. Test it once with `make hosted-off`, then
   `make hosted-on`.
10. **Smoke test.** `make smoke-hosted` with `SMOKE_CONSOLE_TOKEN`, `SMOKE_STUDENT_TOKEN` and
    `SMOKE_PARENT_TOKEN`: each test person signs in on the website, and in the browser's console
    runs `JSON.parse(localStorage.getItem(Object.keys(localStorage).find(k => k.endsWith("-auth-token")))).access_token`
    (tokens last an hour; never share them). It prints pass or fail per step.

- **Off and on.** `make hosted-off` stops the alert service (data, database and VM stay);
  `make hosted-on` starts it again.
- **Back to the Mac.** `make app-env-local`, then `make demo` as before.
- **Backups.** Every night at 08:30 UTC to `/opt/campus-safety/state/backups` on the VM, 14 kept.
  Restore into an empty database: drop its `public` schema, then
  `pg_restore --no-owner --dbname <url> <file>`. A copy off the VM waits on a storage-key decision.
