# Forms — repository and StudioHub module plan

Version 0.3 · 4 Dec 2026 (F0–F4 done: 0.11.0 released and in the catalog)

FormStudio 1.0.1 was built on 19 Nov 2026 (FastAPI, SQLite, Preact; 115 tests), before the
Dec renames, the shared Caddy (studio-edge), the `studioapps.*` namespace package, GHCR under
`studioappsorg`, and studio-checks. This plan brings it into line with Ledger, Campaign and
Timekeeper so StudioHub can list, install and run it. It changes how the app is packaged and signed
in to; it doesn't change what the app does. Pages already connects to it (its form list from
`/api/v1/forms`, and hosted forms framed from `/f/<slug>?embed=1`), so those addresses stay.

## 1. Names

As decided on 1 Dec: a plain name, **Forms**.

| | Value |
|---|---|
| Product name | **Forms** (formerly FormStudio) |
| Repository | `studioappsorg/forms` |
| Image | `ghcr.io/studioappsorg/forms` |
| Hub slug and path | `forms` → `studio.<domain>/forms`, hosted `<account>.getstudioapps.com/forms` |
| Install address | `https://getstudioapps.com/forms` |
| Python package | `studioapps.forms` (distribution `studioapps-forms`) |
| Command | `forms` |
| Settings | `FORMS_*` |
| Version | `0.11.0`, the first release (1.0 after real users, as for the others) |

FormStudio was never released, so nothing needs old image names. Its old names go on the retired
list in studio-checks.

## 2. Iterations

| | Work | Done when |
|---|---|---|
| F0 | Repository: the FormStudio history pushed, CI and release workflows from Timekeeper's, dotfiles | CI green on `main` |
| F1 | Renames: `studioapps.forms`, `FORMS_*`, `forms` command, MailStudio → Campaign and LedgerStudio → Ledger in the app and its integrations, F5 on a Mac | All existing tests pass; F5 opens the app |
| F2 | Behind StudioHub (`STUDIO_HUB=on`): the same contract as Timekeeper's `hub.py` — gateway headers believed only from the gateway, account folder `<data>/<account>/forms/`, `/_studio/` calls (manifest, health, provision, people, sync, stats, moving logins over), the hub's bar on the team's pages, customers' pages (hosted forms, the embed script, submitting answers and uploads) as public paths, the Studio network refused for outgoing calls | Unit tests, plus `tests/live` behind a real StudioHub and Caddy, in CI |
| F3 | Installer on studio-edge, `install/server-test.sh` | Dry run and shellcheck in CI |
| F4 | Release `v0.11.0`, studio-checks entry, StudioHub catalog entry, website redirect | `check.py live` green; Forms offered in Account > Apps |

## 3. Decided while building

- Roles are Forms' own, `owner` (Owner) and `member` (Member), unmapped.
- Public paths: `/f/` (hosted forms: shown, answered with files, the spam challenge, thanks) and
  `/embed/` (the scripts websites embed forms with). Hosted forms inline their styles and scripts,
  so nothing else is needed. No team page starts with either.
- Forms was one database per install. Behind the hub each account has its own folder,
  `<data>/<account>/forms/` (database, uploads, backups); the settings follow the account the
  request or the worker's pass is for, so the rest of the code didn't change.
- Behind the hub the team's pages may be framed by the hub only (`SAMEORIGIN`); hosted forms can be
  framed anywhere, as before.
- Pages keeps working: it lists forms with an API key through `/forms/api/v1/`, and frames
  `/forms/f/<slug>?embed=1`.
- The 0.1–1.0 history wasn't carried over (the 1.0.1 zip had no `.git`); the repository starts
  from 1.0.1.
- Ledger's `POST /api/v1/tasks` (for quote requests) still doesn't exist; left as it is.
