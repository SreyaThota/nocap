# Phase D: the web app

Branch `phase/d-web`. Written 10 Dec 2026, last updated 11 Dec.

## Why this phase

Until now NoCap was a command and an API. The people who get a broken e-invoice have a browser and a
phone: they need to drop a file in, see whether KoSIT accepts it, and know whom to ask for what.

## How the pieces fit

```
browser ──> web (Next.js, port 3000) ──/v1/*──> api ──> postgres <── worker ──> kosit
```

The browser talks to one address. The web server sends the pages and passes every `/v1` call to the
API unchanged; it stores nothing.

## What was built

### 1. A typed API client
`frontend/src/api/schema.d.ts` is generated from `contracts/openapi.yaml` and nothing about the API is
written by hand. If the contract changes, the type check fails where a screen no longer fits, and CI
fails if the generated file is out of date.

### 2. Upload
One page with a drop zone that is also an ordinary file button, so phones and keyboards use the
browser's own file picker. A file over 10 MB is refused before it is sent, which saves a slow upload;
the server still checks everything itself.

### 3. Progress
The check page asks the API every second and shows the three steps it reports (format, official check,
explanations). Asking again and again is the simplest thing that works for a job of about 10 seconds
(KoSIT's own log on this laptop: 8 to 11 s a file).

### 4. The result
The headline and its colour come from the API: the colour only from `validation.outcome`, the sentence
word for word. Errors are grouped by who has to fix them, NoCap's hints sit in a dashed box outside the
official result, and the KoSIT report, PDF, CSV and delete are below ([UI.md](../UI.md)).

### 5. German and English
Every text is in `frontend/messages/`, German by default, and the language button stores a cookie. A
test holds the two files to the same keys and the same blanks, and [DE_REVIEW.md](../DE_REVIEW.md) lists
the German sentences I am least sure of.

### 6. Privacy and imprint
Both pages exist, with yellow TODO marks where only you can answer. The privacy text says what the
code does; I checked the container logs for IP addresses, file names and invoice values after real
uploads and found none.

### 7. A fifth container
`docker compose up` now also builds and starts the web app, read-only and without rights, reachable
from this laptop only unless you switch that off. It cannot reach the database. It lets a request body
through up to 11 MB, a little above the API's own limit, so that the API is the one that refuses a file.

### 8. Tests
`frontend/e2e/screens.spec.ts` shows every screen state using the contract's recorded answers, because
a failed check or a PDF without XML is hard to produce on demand. `live.spec.ts` uploads a real valid
and a real broken invoice to the running stack; `npm run lighthouse` scores accessibility; a CI job
`web` runs all of it.

## How to run it

With Docker running, from the repo root, then open <http://127.0.0.1:3000>:

```powershell
docker compose up --build -d --wait
```

The browser tests (the first line raises the upload limit, which the tests would otherwise hit):

```powershell
$env:NOCAP_UPLOADS_PER_MINUTE = "60"
```

```powershell
docker compose up --build -d --wait
```

```powershell
cd frontend; npm.cmd ci; npx.cmd playwright install chromium; npm.cmd run check; npx.cmd playwright test; npm.cmd run lighthouse
```

`npm.cmd` and `npx.cmd`, because Windows PowerShell blocks the `npm` and `npx` scripts by default.

### From your phone

Phone and laptop on your own Wi-Fi. The phone needs iOS 16.4 or newer, or Chrome 111 or newer (what
Next.js 16 supports). Get the two sample files onto the phone:
`validator\fixtures\01.01a-INVOICE_ubl.xml` (accepted) and `data\broken\ubl-no-buyer-reference.xml`
(rejected, rule BR-DE-15). If your `.env` has an `ANTHROPIC_API_KEY`, the broken file makes a real
model call.

```powershell
$env:NOCAP_WEB_BIND = "0.0.0.0"
```

```powershell
docker compose up -d --build --wait
```

```powershell
ipconfig
```

On the phone open `http://<the laptop's IPv4 address>:3000`. Do not count on a firewall question: if
Docker is already allowed in, none appears. On this laptop it is allowed on networks Windows calls
"Public", so while the app is switched on, anyone on the same network can open it. Use your own Wi-Fi
and close it again afterwards:

```powershell
Remove-Item Env:NOCAP_WEB_BIND
```

```powershell
docker compose up -d --wait
```

## Done when, checked

### 1. On your phone a valid and a broken file show the right result: NOT DONE, yours

What I could check without a phone: the live tests in a browser set to a Pixel 7's size, and once more
over plain HTTP under a made-up network name pointing at this laptop, because browsers treat that more
strictly than `localhost` (5 passed: the check that the browser did treat it so, and the four invoice
runs). On 11 Dec I also switched Wi-Fi access on for a few minutes and ran the two German invoices from
the laptop against its Wi-Fi address (2 passed). None of this is a phone, and no other device or the
firewall was involved.

### 2. Playwright passes in CI: yes

The `web` job of [CI run 48690905179](https://github.com/SreyaThota/nocap/actions/runs/48690905179)
(commit 7ea265f, first run, on Linux):

```
Running 68 tests using 2 workers
  68 passed (1.5m)
100  /
100  /check/<a rejected invoice>
100  /privacy
100  /imprint
all pages at least 95 (Lighthouse accessibility)
```

In the same run `tests` (838 run, OK, no skips, coverage 97.1%), `lint`, `types`, `audit`, `secrets` and
`smoke` passed. `image-scan` was skipped: it runs on a pull request, and there was none yet.

Six browser tests were added on 11 Dec (going back after an upload, the link to an earlier check, a file
just under 10 MB, each at two widths). The pull request's CI passed them
([run 48697619425](https://github.com/SreyaThota/nocap/actions/runs/48697619425), commit e0b21b1):
`74 passed`, Lighthouse 100 on the four pages, `tests` 838 run, OK, no skips, coverage 97.1%, and
`image-scan`, `lint`, `types`, `audit`, `secrets` and `smoke` passed.

### 3. Lighthouse accessibility at least 95: yes

`npm run lighthouse`:

```
100  /
100  /check/<a rejected invoice>
100  /privacy
100  /imprint
all pages at least 95 (Lighthouse accessibility)
```

### Also run

| Command | Result |
|---|---|
| `npm run check` (lint, types, generated API types up to date) | passed |
| `npm audit` | 0 vulnerabilities |
| `sh scripts/smoke.sh` | one real accept, one real reject |
| `python tests/ci.py --fast` (11 Dec) | 838 run, OK, 8 known local skips, 100 s |
| `ruff check`, `ruff format --check`, `mypy` | clean |

On the evening of 10 Dec the same run took 244 and 272 s, over the 3-minute limit, with 1.4 of 15.7 GB
of memory free at the slower one. It was the laptop's load: nothing about the tests changed, and I
moved none to CI only.

## Screenshots

Taken by the live test in German, with sample invoices from KoSIT's test suite (the names are its
placeholders): `$env:SCREENSHOTS = "1"; npx.cmd playwright test e2e/live.spec.ts`.

| Phone, accepted | Phone, rejected |
|---|---|
| ![accepted invoice on a phone](img/D-phone-valid.png) | ![rejected invoice on a phone](img/D-phone-broken.png) |

| Desktop, accepted | Desktop, rejected |
|---|---|
| ![accepted invoice on a desktop](img/D-desktop-valid.png) | ![rejected invoice on a desktop](img/D-desktop-broken.png) |

The rejected one shows "Noch nicht zugeordnet": without a model key, and with no reference text checked
yet ([EVAL_REVIEW.md](../EVAL_REVIEW.md)), BR-DE-15 has no explanation and no owner.

## Choices I made that you did not decide

The first three are in [DECISIONS.md](../DECISIONS.md), 10 Dec:

- An accepted invoice with notes is **green**. The API contract's description calls it yellow; your
  brief names green, red and neutral.
- The upload limit is **not fixed** for visitors behind the web server, although my plan said it would
  be. Believing the forwarded address would let anyone dodge the limit. It belongs to the load balancer
  in Phase E.
- The web server passes `/v1` to the API; the language is a cookie.
- Delete asks once, on the page, before it deletes.

## Not done

- The phone test (above).
- No real call to the Claude API. The "written by an AI" card has only been seen with the contract's
  example text.
- Privacy and imprint have TODOs and no legal check.
- No native speaker has read the German.
- No test with a screen reader; automatic checks find only part of the problems.
- Not tried in Firefox or Safari (an iPhone uses Safari).
- No history page, no landing page (backlog).
- After a failed explanation, waiting 24 hours before asking again (P4-01) is decided, not built.

## Interview questions

1. The headline's colour comes only from `validation.outcome`. What could go wrong if the web app
   worked it out from the findings, and how would a test notice?
2. Most browser tests answer the API's calls with the contract's examples. What can such a test never
   catch, and what catches it instead?
3. The web server passes `/v1` on to the API. Which address does the API now see for an upload, and why
   not simply trust `X-Forwarded-For`?
4. The API types are generated from the contract. What happens if the server starts sending something
   the contract does not say?
5. What keeps a seller name like `<img onerror=...>` from running in the page, and how much would the
   content security policy help if that failed?
