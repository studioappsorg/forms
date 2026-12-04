# FormStudio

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
- **Studio Apps**: add people to MailStudio lists, create LedgerStudio tasks, or send
  signed webhooks.

The [guide](docs/README.md) covers using and running it; [integrations](docs/integrations.md)
covers what it sends to other apps.

## Install

On a fresh Ubuntu or Debian server with a domain pointing at it:

```sh
curl -fsSL https://getstudioapps.com/install/formstudio | sudo bash
```

The installer sets up Docker, FormStudio and Caddy (which gets the HTTPS certificate),
adds a `formstudio` command for updates, backups and logs, and backs up daily. Open the
address it prints and create your account: the first person becomes the owner.

## Develop

```sh
# Server (Python 3.12+)
python3 -m venv .venv && .venv/bin/pip install -e 'server[dev]'
FORMSTUDIO_DATA_DIR=./data .venv/bin/formstudio serve        # http://localhost:8080

# Web app (Node 22)
cd web && npm ci && npm run dev                             # rebuilds web/dist on change

# Checks, as CI runs them
cd server && ruff check . && ruff format --check . && mypy formstudio && pytest -q
cd web && npm run typecheck && npm run build
```

In VS Code, open the folder and press F5. The first time, it creates `.venv` (Python 3.12 or
newer) and installs the server and the web app's packages (`scripts/dev-setup.mjs`); after that
it skips straight through. It then builds the web app, starts the server and opens FormStudio in
Edge once the server is ready, with breakpoints working in both the Python and the TypeScript.

## Layout

| Folder | What's in it |
| --- | --- |
| `server/` | The API, public form pages and background worker (FastAPI, SQLite) |
| `web/` | The web app (Preact, built with esbuild) |
| `install/` | The one-line installer |
| `docs/` | User and API documentation |

The API is the product: the web app uses the same `/api/v1` endpoints as scripts and other
Studio apps. Interactive API docs are at `/api/docs` on any install.
