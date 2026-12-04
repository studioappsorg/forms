# FormStudio — Feature List

17 November 2026 · Gavin

## Overview

*Status: everything in v1 below is built (1.0.0). “After 1.0” is still to come.*

FormStudio is a self-hosted form builder for small businesses: contact, enquiry, booking-request and simple survey forms, with submissions that flow straight into MailStudio and LedgerStudio.

- **Who it's for:** micro businesses, sole traders and organisations who don't want to pay for Typeform, Jotform or Google Forms, or hand their customers' data to them.
- **Principle:** everything you need and nothing you don't. A form is up and embedded on a site within 5 minutes of install.
- **Stack:** same as the rest of Studio Apps: VPS self-install, API first, SQLite, Preact web app, MIT licence.
- **Home:** presented and downloaded from getstudioapps.com, with no separate domain.

## Form builder (v1)

One screen: fields on the left, live preview on the right, settings in a side panel. Same top-toolbar layout as MailStudio.

- Add, reorder (drag) and remove fields; mark fields required.
- Labels, placeholder and help text per field, written with the shared Studio editor where rich text is needed.
- Basic validation: required, email, number range, max length.
- Simple conditional logic: show or hide a field based on one earlier answer. One rule per field, no rule builder.
- Multi-step forms: split into pages with a progress bar.
- Theme per form: colours, font and corner radius through CSS variables, with light and dark presets.
- Thank-you message or redirect URL after submit.
- Starter templates: contact, enquiry, quote request, event RSVP, feedback survey.
- Duplicate a form; open and close a form, or schedule a close date or a submission limit.

## Field types (v1)

Twelve field types cover nearly every small-business form; anything else waits for a real request.

| Field | Notes | Maps to a contact |
| --- | --- | --- |
| Short text | Single line | Name, company |
| Long text | Multi-line, character limit | No |
| Email | Validated format | Email |
| Phone | Free format, optional country hint | Phone |
| Number | Min, max, step | No |
| Date | Date picker, optional min and max | No |
| Single choice | Radio buttons or dropdown | Tag (optional) |
| Multiple choice | Checkboxes | Tags (optional) |
| Yes / no | Toggle | No |
| Consent | Required checkbox with linked terms; adds to a MailStudio list when ticked | Mailing consent |
| File upload | Size and type limits, stored on disk | No |
| Hidden | Prefilled from URL, e.g. campaign or source | Source |

Layout blocks (heading, text paragraph, divider) sit alongside fields but collect nothing.

## Submissions and notifications (v1)

Every submission lands in an inbox per form, and someone is told about it straight away.

- **Inbox:** list and detail view, newest first; mark as new, read or done; star; search and filter by date and status.
- **Notes** on a submission, so you can record a follow-up.
- **Export** to CSV, per form or filtered.
- **Delete** single submissions or bulk-delete older than a set age, for privacy.
- **Owner notification** email per form, to one or more addresses, with the answers in the body and reply-to set to the submitter.
- **Auto-reply** to the submitter: a Markdown template with merge fields such as `{{name}}`, rendered by the shared renderer.
- Emails go out through the same sending setup as MailStudio (SMTP, Postmark, Mailgun, SMTP2GO, AuthSMTP), configured once.
- **Simple stats** per form: views, submissions and completion rate for the last 30 days.

## Studio Apps integration

FormStudio works fully on its own; each integration switches on only when the other app's API location and key are entered in Settings.

```mermaid
flowchart LR
    V[Visitor submits form] --> F["FormStudio<br/><small>spam check, store, route</small>"]
    F -->|always| E[Email owner and auto-reply]
    F -->|consent ticked| M[Add to MailStudio list]
    F -->|quote-request forms| L[Task in LedgerStudio: write quote]
    F -->|URL set| W[POST to webhook]
```

- **Contact fields:** fields mapped as name, email, phone, company or source are passed to MailStudio and LedgerStudio with each action. A shared contacts layer across the apps comes after 1.0.
- **MailStudio:** a ticked consent field adds the submitter to a chosen list, with the consent wording and timestamp stored as proof.
- **LedgerStudio:** a quote-request form creates a task to write a quote, with the submitter's details and answers attached and a link back to the submission.
- **Shared editor and renderer:** used for help text, the thank-you message and auto-reply templates.
- **Webhooks:** POST each submission as JSON to any URL, for everything outside the family.
- **Per-form routing:** each form chooses which of these actions run, so a feedback survey doesn't create contacts.

## Embedding and publishing (v1)

Every form can be shared three ways, all served by the FormStudio install itself.

1. **Hosted page:** a clean public URL such as `forms.example.com/f/enquiry`, themed, mobile-first.
2. **Script embed:** one `<script>` tag that renders the form inline and resizes to fit; works in WordPress, Kirby or plain HTML.
3. **iframe embed:** fallback for site builders that strip scripts.

- Prefill fields from URL parameters, e.g. `?source=newsletter`.
- Accessible by default: labels, keyboard navigation, visible focus, error messages tied to fields.
- Lightweight: the public form loads no framework, and works with JavaScript disabled for single-page forms.

## Spam protection and privacy (v1)

Spam is stopped without third-party CAPTCHAs, and the data never leaves the user's own server.

- **Honeypot field** and a minimum time-to-submit check on every form.
- **Rate limit** per IP address, per form.
- **Optional proof-of-work challenge** (e.g. ALTCHA, self-hosted) for forms that still attract spam; Turnstile or hCaptcha only as an opt-in.
- **Suspected spam** goes to a spam folder rather than being deleted, so false positives can be recovered.
- **Retention setting** per form: keep submissions for a set number of days, then delete automatically.
- **Consent records:** the exact wording shown, the timestamp and the form version are stored with each consent.
- **Data export and erasure** per contact email, to answer access and deletion requests under the Australian Privacy Act, NZ Privacy Act and GDPR.
- No tracking scripts or cookies on public forms.

## Architecture and API

Same shape as MailStudio and LedgerStudio: the API is the product, the Preact web app is its first client.

- **Install:** one-line installer on a VPS, same pattern as MailStudio; first form live in under 5 minutes.
- **Storage:** SQLite in WAL mode. Tables: `forms`, `form_versions`, `fields`, `submissions`, `answers`, `files`, `integrations`, `users`, `api_tokens`. Uploads on disk, paths in the database.
- **Form versions:** each publish snapshots the form, and every submission records the version it was made against, so editing a live form never scrambles old answers.
- **Public endpoints:** `GET /f/{slug}` (hosted page), `GET /f/{slug}.js` (embed), `POST /f/{slug}` (submit). Rate-limited, no auth.
- **Private API (token auth):** forms CRUD, publish, duplicate; submissions list, read, update status, export, delete; stats; integrations; webhooks.
- **Background jobs:** notification and auto-reply emails, webhooks with retries, retention clean-up, all off the request path.
- **Users:** a small number of users per install, owner and member roles.

## After 1.0

Add these only when users ask for them.

- **Shared contacts:** one contact record across FormStudio, MailStudio, LedgerStudio and BookStudio, so a person isn't held several times.
- **Payments:** Stripe deposit or fee on submit, recorded in LedgerStudio.
- **BookStudio link:** an appointment-picker field once BookStudio exists.
- **Calculated fields:** totals from number and choice fields, e.g. a simple quote estimate.
- **Signature field** for consent and simple agreements.
- **Multi-rule conditional logic** (AND / OR).
- **Partial-submission saving** for long multi-step forms.
- **Translations** of a form's labels and messages.
- **PDF copy** of each submission, rendered by the shared renderer.

## Deliberately left out

These would turn FormStudio into Typeform or a survey platform, which is not the job.

- One-question-at-a-time "conversational" forms.
- Quiz scoring, survey analytics, charts and cross-tabs.
- A visual logic builder or workflow automation.
- A hosted or SaaS version.
- Integrations with Zapier, Google Sheets or CRMs; the webhook covers these.
- AI form generation.
