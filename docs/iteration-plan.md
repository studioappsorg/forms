# FormStudio — Iteration Plan (0.1 to 1.0)

17 November 2026 · Gavin

**Status: built, 0.1 to 1.0 (November 2026).** Where the build differs from the plan:

- **0.2:** fields live in the form's definition (one JSON document, versioned when published) rather than a separate `fields` table. The one-field-at-a-time API endpoints work on it.
- **0.7:** the script embed puts the form in a frame that sizes itself to fit, rather than into the page's own HTML, so a website's styles and the form's can't clash.
- **0.9:** each delivery's log is its job (status, attempts, last error) rather than a separate `webhook_deliveries` table. MailStudio is reached through its existing endpoints; LedgerStudio's `POST /api/v1/tasks` still needs building (see `integrations.md`).
- **Added:** a getting-started checklist, daily view counts for completion rates, and a load test (about 200 answers a second on one process, with no errors).

Each iteration ends with something that installs, runs and can be tagged. The order follows the path of a submission: build a form → publish it → receive answers → get told → keep spam out → embed it anywhere → richer forms → hand off to the other apps → harden for 1.0.

| Version | Theme | Usable result |
| --- | --- | --- |
| 0.1 | Foundation | Installs on a VPS, log in, empty app shell |
| 0.2 | Forms and fields | Build a form and preview it |
| 0.3 | Publish and submit | Share a hosted link and receive real submissions |
| 0.4 | Submissions inbox | Work through, annotate and export submissions |
| 0.5 | Email | Owner notification and auto-reply on every submission |
| 0.6 | Spam and privacy | Safe to put on a public site |
| 0.7 | Embedding and theming | Drop a form into WordPress, Kirby or any page |
| 0.8 | Richer forms | Multi-step, conditional logic, file uploads, templates |
| 0.9 | Integrations | MailStudio lists, LedgerStudio tasks, webhooks, stats |
| 1.0 | Release | Tested, documented, upgradeable, on getstudioapps.com |

---

## 0.1 — Foundation

**Goal:** the same skeleton as MailStudio and LedgerStudio, so everything after it is features.

- One-line installer, systemd service, reverse-proxy config, HTTPS.
- SQLite in WAL mode with a migration runner.
- Core tables: `users`, `api_tokens`, `settings`.
- Auth: login, sessions, owner and member roles, API tokens.
- Preact web app shell: logo top left, one horizontal top toolbar, empty sections.
- Settings screen: site name, base URL, time zone.
- Health endpoint and structured logging.

**Done when:** a fresh VPS goes from installer to logged-in app in under 5 minutes.

## 0.2 — Forms and fields

**Goal:** build a form end to end, but not publish it yet.

- Tables: `forms`, `fields`.
- API: forms create, read, update, delete, duplicate; fields add, update, reorder, remove.
- Builder screen: field list with drag reorder, live preview, resizable settings panel.
- All 12 field types except file upload, plus layout blocks (heading, text, divider).
- Per-field label, placeholder, help text, required flag.
- Validation rules: required, email, number range, max length.

**Done when:** a contact form with every basic field type can be built and previewed.

## 0.3 — Publish and submit

**Goal:** real people can fill in a form.

- Tables: `form_versions`, `submissions`, `answers`.
- Publish snapshots the form as a version; submissions record their version.
- Public endpoints: `GET /f/{slug}` hosted page and `POST /f/{slug}` submit.
- Server-side validation that matches the builder's rules.
- Thank-you message or redirect URL.
- Hosted page works with JavaScript disabled for single-page forms.
- Open or close a form manually.

**Done when:** a hosted link collects submissions and editing the live form doesn't disturb old answers.

## 0.4 — Submissions inbox

**Goal:** submissions are something you can work through, not a raw list.

- Inbox per form, newest first; detail view.
- Status (new, read, done), star, notes.
- Search and filter by date and status.
- CSV export, per form or filtered.
- Delete single submissions and bulk-delete older than a set age.

**Done when:** a week of enquiries can be triaged, noted and exported without leaving the inbox.

## 0.5 — Email

**Goal:** nobody has to check the inbox to know something arrived.

- Background job queue (needed from here on).
- Sending setup shared with MailStudio: SMTP, Postmark, Mailgun, SMTP2GO, AuthSMTP; test-send button.
- Owner notification per form to one or more addresses, reply-to set to the submitter.
- Auto-reply to the submitter: Markdown template with merge fields such as `{{name}}`.
- Uses the shared Studio renderer; if it isn't ready, a local markdown-it renderer behind the same interface.
- Failed sends retried and visible on the submission.

**Done when:** a submission produces both emails within a minute, through any supported provider.

## 0.6 — Spam and privacy

**Goal:** safe to put on a public website.

- Honeypot field and minimum time-to-submit on every form.
- Rate limit per IP address, per form.
- Optional self-hosted proof-of-work challenge (e.g. ALTCHA); Turnstile and hCaptcha as opt-ins.
- Spam folder with "not spam" recovery.
- Retention setting per form, with automatic clean-up job.
- Consent records: wording shown, timestamp, form version.
- Data export and erasure by email address.
- No tracking scripts or cookies on public forms.

**Done when:** a form left on a public page for a week collects real submissions and quarantines bot traffic.

## 0.7 — Embedding and theming

**Goal:** forms live on the user's own site, looking like their site.

- `GET /f/{slug}.js` script embed, rendered inline, auto-resizing.
- iframe embed as a fallback.
- Prefill fields from URL parameters, including hidden fields.
- Theme per form: colours, font, corner radius through CSS variables; light and dark presets.
- Accessibility pass: labels, keyboard navigation, focus, error messages tied to fields.
- Public form loads no framework; check page weight.

**Done when:** the same form embeds cleanly in WordPress, Kirby and a plain HTML page, and passes a keyboard-only test.

## 0.8 — Richer forms

**Goal:** the remaining v1 form features.

- Multi-step forms with a progress bar and per-step validation.
- Conditional logic: show or hide a field from one earlier answer.
- File upload field: size and type limits, stored on disk, total storage limit, included in retention and erasure.
- Schedule a close date or a submission limit.
- Starter templates: contact, enquiry, quote request, event RSVP, feedback survey.

**Done when:** a three-step quote-request form with a conditional field and a file upload works hosted and embedded.

**Wrap-up reminder, before starting 0.9:**

- [ ] MailStudio API has an endpoint to add a subscriber to a list, with consent wording and timestamp.
- [ ] LedgerStudio API has an endpoint to create a task, with contact details, notes and a link back.

## 0.9 — Integrations

**Goal:** submissions flow into the rest of Studio Apps.

- Tables: `integrations`, `webhook_deliveries`.
- Settings: API location and key for MailStudio and LedgerStudio, with a connection test.
- Contact field mapping (name, email, phone, company, source).
- MailStudio: ticked consent adds the submitter to a chosen list, with consent proof.
- LedgerStudio: quote-request forms create a task to write a quote, with details, answers and a link back.
- Webhooks: JSON POST, signed, retried with backoff, delivery log.
- Per-form routing: choose which actions run.
- Stats per form: views, submissions, completion rate over 30 days.

**Depends on:** a MailStudio API endpoint to add a subscriber, and a LedgerStudio API endpoint to create a task. Add these to their roadmaps before starting 0.9.

**Done when:** one submission adds a MailStudio subscriber, creates a LedgerStudio task and fires a webhook, and each step can fail without blocking the others.

## 1.0 — Release

**Goal:** something a small business can install and trust.

- Test suite over the API and public endpoints; load test the submit endpoint.
- Security review: input handling, upload handling, rate limits, token scopes.
- Upgrade path: migrations tested from every 0.x, backup before upgrade.
- Backup and restore command (database plus uploads).
- Installer polish and a first-run guide that ends with a published form.
- User docs and API reference.
- FormStudio page and download on getstudioapps.com.

**Done when:** a new user installs it, publishes a form and receives a submission email in under 5 minutes, following only the docs.
