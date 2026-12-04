# Forms — repository and StudioHub module plan

Version 0.1 · 4 Dec 2026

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

## 3. To confirm in the code (F2)

- Roles: FormStudio's own (likely owner and editor) become the manifest's roles, unmapped.
- Public paths: the hosted form page (`/f/`), the embed script, the public submit and upload API,
  and anything a respondent's browser loads. Each must keep its slash so no team page matches.
- Where uploads are stored, so they land in the account's folder with its database.
- Pages' integration still works through the hub (an API key per account, as today).
- The quote-request → Ledger task link: Ledger's `POST /api/v1/tasks` was never built; left as it is.
