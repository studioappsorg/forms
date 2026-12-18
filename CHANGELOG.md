# Changelog

## 0.20.0 (2026-12-18)

- **Fits the screen it's on**, as AstrologyStudio does: Forms scales itself to the window, a
  little smaller on a small laptop (down to 80%) and larger on a big screen (up to 140%), so a
  screen shows in full with nothing cut off and no empty space around it. It follows the window as
  you resize it. Phones keep their own size, and printing is always at 100%.
- **Text size**, in StudioHub's Appearance: Fit to screen (the standard), or a set 90%, 100%, 115%
  or 130%, for that device. Forms follows it.
- Uses @studioapps/ui 0.7.0.
- Dragging the builder's panel edges, and scrolling to the chosen question, stay right at any size.

## 0.17.0 (2026-12-12)

- Loads the Demo module's sample business: StudioHub's signed `GET /_studio/accounts/{a}/demo`
  says whether the account is empty, and `POST …/demo/load` writes the sample forms, their views
  and six months of answers (with consent records and notes) in one go. Nothing is emailed or
  passed on. The manifest says `"demo": {"format": 1}`.

## 0.16.2 (2026-12-10)

- **More answers**, at the bottom of How to on every screen, opens Help: short questions, one open at a time.
- **Getting started is done on the page:** name your business, connect email, make a form from a template, publish it and copy its link, then try it. The steps sit in a row, with the open one below, so nothing scrolls. Help links back to it any time.

## 0.16.1 (2026-12-10)

- **Lists in popups fill the popup** instead of showing three rows, and nothing in a popup scrolls:
  more rows are on the next page. (studioapps-common 0.4.1)

## 0.16.0 (2026-12-09)

- **The builder:** bigger icons, buttons and words under Add, with more room between the groups,
  and the same background behind the form as in the middle of every other app.
- **Behind StudioHub,** Getting started no longer has a step for email: it's set up there.
- **Shared code:** StudioHub's checks, the database, ids and errors come from studioapps-common.

## 0.15.0 (2026-12-08)

An app, not a web site: on a computer the window doesn't scroll.

- **Side panels on every screen:** what to do next on the left, How to on the right.
- **An easier builder:** click anything in the form to change it, with move, copy and delete beside
  it. Undo and redo, plainer names, and short tabs in place of long panels.
- **Tabs:** a form has Build, Answers, Figures, Settings and Share; its settings, Share and the
  app's Settings are tabs too.
- **Pop-up boxes** for a new form, person or key, and for "Are you sure?".
- **Pages:** forms and answers show a page at a time, with Back, Next and a jump. The API's lists
  take an `offset` and then give a `total`; calls without one are unchanged.
- **Copy or delete a form** from its settings.
- The Studio Apps colours: linen, and navy in dark mode.
- Behind StudioHub, Forms no longer shows its own email set-up, Users or account, and Getting
  started counts email as done.

## 0.14.2 (2026-12-06)

Behind StudioHub:

- **Fixed: new answers never reached the hub** ("Couldn't reach StudioHub: That's one of the
  Studio apps' own addresses"). The check that keeps webhooks and integrations off the Studio
  apps' network also stopped Forms' own calls to the hub. Calls to the hub's address (set by the
  hub, never by a person) now skip it. This had stopped the hub's activity feed, Home and
  automations hearing about answers since 0.12.0.
- **Emails go through the hub** (StudioHub design §5.3): notifications and auto-replies are handed
  to StudioHub, which sends them with the account's sending setup, through Campaign's
  Notifications when Campaign is there. Forms no longer needs its own email service or "from"
  address behind the hub, and Settings → Sending email says so. If the hub can't be reached the
  email waits and is tried again; it's never sent another way.
- **Fixed:** with no "from" address set, emails were built with the address "None".

## 0.14.1 (2026-12-06)

- **Fixed: answering a hosted form behind StudioHub gave "Method not allowed" (405).** The form
  sent its answer to `/f/<form>` at the hub's root instead of `/forms/f/<form>`; its spam check
  and thank-you page had the same fault. They now use the address Forms lives at. On its own,
  Forms was unaffected.

## 0.14.0 (2026-12-06)

StudioHub automations (F6, contract 2):

- **Event `response.received`** for each answer, to the hub and to webhooks alike: the answer's
  form, name, email, phone, answers, contact details and whether consent was ticked
  (`docs/integrations.md`). The manifest carries an example, for the hub's "Test with a sample".
- **Action `response.get`** for the hub's automations, at `POST /_studio/accounts/{a}/actions/{action}`,
  signed. A call that worked is kept for 7 days under its `Idempotency-Key`, so a retry never
  does it twice; a missing answer is `422`.
- **Webhooks send the contract 2 body** (`id`, `type`, `account`, `occurred_at`, `actor`, `data`,
  `link`), with `X-Forms-Event: response.received`. The keys sent before (`event`, `form`,
  `submission`) are still there until 0.16.

## 0.11.1 (2026-12-05)

- **No stray scrollbar behind StudioHub.** Screens that fill the window take the StudioHub
  bar's height off, using the `--studiohub-bar` variable the bar sets (StudioHub 0.1.3 and later).
  On its own, the app fills the window as before.

## 0.11.0 (2026-12-04)

FormStudio is now **Forms**, and joins the other Studio apps' layout. Nothing was ever released
under the old name, so there's nothing to migrate.

- Repository `studioappsorg/forms`, image `ghcr.io/studioappsorg/forms`, install address
  `https://getstudioapps.com/forms`, command `forms`.
- Code in the shared `studioapps` namespace: `studioapps.forms`. Settings are `FORMS_*`; the
  database is `forms.db`.
- MailStudio is now Campaign and LedgerStudio is Ledger, in the app and its API.
- F5 in VS Code works on a Mac as on Windows: it finds Python 3.12+ itself, builds the web app as
  you save, and opens your default browser (port 8110).
- Releases can be started from GitHub (Actions → Release → Run workflow).
- **Behind StudioHub** (`STUDIO_HUB=on`): sign-in, the account and roles come from the hub's
  gateway; each account has its own folder (database, files, backups) and one install serves them
  all; the hub's `/_studio/` calls (manifest, provisioning, people, sync, stats, moving logins
  over); hosted forms and embed scripts as public paths; the worker runs for every account;
  StudioHub's bar on the team's pages, which only the hub may frame.
- Behind StudioHub, outgoing calls can't reach the Studio apps' own network; on a hosted hub, no
  private address.
- Tested behind a real StudioHub and Caddy (`tests/live`, also in CI).
- The installer runs Forms behind the server's shared Caddy (studio-edge 0.1.0, pinned by SHA-256),
  in `/opt/studioapps/forms`, so other Studio apps can share the server. The `forms` command gains
  `logs access` and `uninstall`. `install/server-test.sh` runs the real installer on a throwaway VM.
- Version numbers restart at 0.11.0, like the other apps before their 1.0.

## 1.0.1

- Fixed: hosted forms, the Answers export and housekeeping failed on Windows with
  "Something went wrong", because Windows has no time zone database. FormStudio now
  brings its own (the `tzdata` package).
- Pressing F5 in VS Code sets up a fresh clone (`.venv`, the server, the web app's
  packages), then opens FormStudio in Edge once the server is ready.

## 1.0.0

The first release. Everything below, tested, with a getting-started checklist, security
headers that stop the app being framed, upgrades checked from every earlier version, and
a load test (about 200 answers a second on one process).

## 0.9.0: Integrations

MailStudio lists, LedgerStudio tasks (needs LedgerStudio's new `POST /api/v1/tasks`),
signed webhooks, and 30-day stats on the Answers tab.

## 0.8.0: Richer forms

Steps, conditional questions, file uploads, closing on a date or after a number of
answers, and templates (contact, enquiry, quote request, RSVP, feedback).

## 0.7.0: Embedding and theming

A self-sizing script embed and a plain frame, filling answers from the address, and a Look
panel (light or dark, colours, corners, font). Checked for keyboard use and labels.

## 0.6.0: Spam and privacy

A honeypot, a signed timing token and rate limits on every form, with a Spam folder. An
optional proof-of-work puzzle, or Turnstile or hCaptcha. Consent records, automatic
deletion after a number of days, and privacy requests (find, export, erase).

## 0.5.0: Email

Notifications and auto-replies through Postmark, Mailgun, SMTP2GO, AuthSMTP or SMTP, sent
by a background worker with retries.

## 0.4.0: Submissions inbox

Status, stars, notes, search, date filters, CSV export, and deleting one, several or old
answers.

## 0.3.0: Publish and submit

Published versions, the hosted page at `/f/<address>`, checks for every field type, and
JSON for scripts.

## 0.2.0: Forms and fields

Form definitions, the builder with a live preview, and the field API.

## 0.1.0: Foundation

The API skeleton, logins and roles, API keys, settings, the web app shell, the installer
and the Docker image.
