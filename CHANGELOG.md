# Changelog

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
