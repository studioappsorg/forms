# Forms

Self-hosted forms for small businesses: contact, enquiry, quote-request and simple
survey forms, with every answer kept on your own server.

Part of [Studio Apps](https://getstudioapps.com): open-source apps that do everything you
need and nothing you don't. MIT licensed.

- **Builder** with a live preview: 12 question types, steps, conditional questions, file
  uploads, templates, and a Look panel for colours and fonts.
- **Share** as a hosted page or a one-line, self-sizing embed; fill answers from the address.
- **Answers inbox** with notes, stars, search, CSV export and 30-day stats.
- **Email**: a notification for every answer and an automatic reply, through Postmark,
  Mailgun, SMTP2GO, AuthSMTP or SMTP.
- **Spam** caught quietly (honeypot, timing, rate limits), with an optional puzzle or captcha.
- **Privacy**: no cookies or tracking on forms, consent records, automatic deletion,
  and privacy requests (find, export, erase).
- **Studio Apps**: add people to Campaign lists, create Ledger tasks, or send
  signed webhooks.

The [guide](docs/README.md) covers using and running it; [integrations](docs/integrations.md)
covers what it sends to other apps.

## Install

On a fresh Ubuntu or Debian server with a domain pointing at it:

```sh
curl -fsSL https://getstudioapps.com/forms | sudo bash
```

The installer sets up Docker and the server's shared Caddy (which handles HTTPS for every Studio
app on the server), runs Forms behind it, adds a `forms` command for updates, backups and logs,
and backs up daily. Open the address it prints and create your account: the first person becomes
the owner. See [install/README.md](install/README.md). To run it with the other Studio apps behind
one sign-in, install [StudioHub](https://getstudioapps.com/hub) and add Forms there.

## Behind StudioHub

Forms can also run as one of the Studio Apps behind [StudioHub](https://getstudioapps.com/hub),
which installs it from Account > Apps. StudioHub then signs people in, and its roles (Owner and
Member) are Forms'. Set `STUDIO_HUB=on` and Forms:

- serves everything under `STUDIO_BASE_PATH` (`/forms`), with StudioHub's bar on the team's pages;
- takes the account and person from the gateway's `X-Studio-*` headers, and believes them only
  from `STUDIO_GATEWAY_IPS`. Its own login, passwords and adding or removing people are off;
  people and roles are managed in StudioHub;
- keeps each account in its own folder of StudioHub's data, `FORMS_DATA_DIR/<account>/forms/`:
  its database (`forms.db`), uploaded files and backups. One install serves every account on a
  hosted hub;
- lets visitors through with nobody signed in: hosted forms (`/f/…`, where answers and files are
  sent) and the embed scripts (`/embed/…`). Its manifest lists them as `public_paths`, so the hub's
  gateway skips sign-in for them;
- answers StudioHub at `/_studio/…` (manifest, health, provisioning, people, sync, stats, and
  moving Forms logins over), checking the hub's signed token against `STUDIO_HUB_URL`'s keys;
- runs its background work (emails, webhooks, clean-up) for every account in turn;
- never calls the Studio apps' own network (`172.31.250.0/24`) for webhooks, Campaign, Ledger or
  email services; on a hosted hub, no private address at all.

| Variable | Meaning |
| --- | --- |
| `STUDIO_HUB` | `on` behind StudioHub; otherwise Forms runs on its own, exactly as before |
| `STUDIO_BASE_PATH` | Where the hub serves it: `/forms` |
| `STUDIO_GATEWAY_IPS` | The gateway's addresses, comma-separated (the shared Caddy: `172.31.250.2`) |
| `STUDIO_HUB_URL` | The hub's internal address, e.g. `http://studiohub-app:8090` |
| `STUDIO_APP_CREDENTIAL` | This install's credential for the hub's API |
| `FORMS_BASE_URL` | The address people use, path included; `{account}` on a hosted hub |

StudioHub sets all of these when it installs Forms. API keys still work, each for its own
account, through `/forms/api/v1/` (Pages lists an account's forms this way). On the server,
commands that work on one account take `--account NAME`, e.g. `forms backup --account acme`.

## Develop

```sh
# Server (Python 3.12+)
python3 -m venv .venv && .venv/bin/pip install -e 'server[dev]'
FORMS_DATA_DIR=./data .venv/bin/forms serve        # http://localhost:8080

# Web app (Node 22)
cd web && npm ci && npm run dev                             # rebuilds web/dist on change

# Checks, as CI runs them
cd server && ruff check . && ruff format --check . && mypy && pytest -q
cd web && npm run typecheck && npm run build
```

In VS Code, open the folder and press **F5** (Run and Debug → Forms). The first time, it finds
Python 3.12 or newer, makes `.venv` and installs the server and the web app's packages
(`scripts/dev_setup.py`); after that it starts in seconds. The server runs on port 8110, rebuilds
the web app as you save, and your browser opens when it's ready. Use the "Server (Python
breakpoints)" configuration to stop in Python breakpoints.

## Layout

| Folder | What's in it |
| --- | --- |
| `server/` | The API, public form pages and background worker (FastAPI, SQLite) |
| `web/` | The web app (Preact, built with esbuild) |
| `install/` | The one-line installer |
| `docs/` | User and API documentation |

The API is the product: the web app uses the same `/api/v1` endpoints as scripts and other
Studio apps. Interactive API docs are at `/api/docs` on any install.
