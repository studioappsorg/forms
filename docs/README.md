# FormStudio guide

FormStudio is a self-hosted form builder: contact, enquiry, quote-request, RSVP and
feedback forms, with every answer kept on your own server. This guide covers using it
day to day and running it. For developers, the API is described live at `/api/docs` on
your install, and [integrations.md](integrations.md) covers MailStudio, LedgerStudio and
webhooks.

## Install

On a fresh Ubuntu or Debian server (1 GB of memory is plenty), with a domain such as
`forms.yourbusiness.com` pointing at it:

```sh
curl -fsSL https://getstudioapps.com/install/formstudio | sudo bash
```

The installer sets up Docker, FormStudio and Caddy (which gets and renews the HTTPS
certificate), adds a `formstudio` command and a daily backup. Open the address it prints
and create your account straight away: the first person to open it becomes the owner.

## Getting started

After creating your account you land on **Getting started**, five steps that tick
themselves off:

1. Name your business (Settings).
2. Connect an email service (Settings → Sending email), then **Check the connection**.
3. Make a form from a template.
4. Publish it.
5. Send it once yourself, and check the answer and the email arrive.

**Finish setting up** in the top bar shows how far you've got, until everything's done.

## Building a form

**Forms → New form**, pick a template, and you're in the builder: fields on the left, a
live preview in the middle, settings for whatever's selected on the right. Drag the
panel edges to resize them. Everything saves automatically; visitors see nothing until
you **Publish**.

- **Add a field** from the tiles at the bottom left. It goes below the one selected.
- **Reorder** by dragging in the list, or with Move up and Move down.
- **Click a field in the preview** to select it.
- **Form details** sets the title, introduction, button text and what happens after
  sending (a thank-you message, or another web page).
- **Look** sets light or dark, the accent colour, other colours, corners and font.

### Field types

| Field | Notes |
| --- | --- |
| Short text, Long text | Optional character limit |
| Email, Phone | Checked for a sensible format |
| Number | Smallest, largest and step (1 for whole numbers) |
| Date | Earliest and latest |
| Single choice | Buttons, or a dropdown list |
| Multiple choice | Tick boxes |
| Yes / no | Two buttons |
| Consent | A tick box with your wording (Markdown links work). Can't be pre-ticked. Each tick is recorded with the exact wording shown. |
| File upload | Photos, PDFs, documents or anything; up to 5 files and 25 MB each |
| Hidden | A value sent with every answer, e.g. where they came from |
| Heading, Text, Divider | Layout: they collect nothing |
| New step | Splits the form into steps with a progress bar, Next and Back |

**Saved as** under each field is the key its answers are stored under (and the column
heading in exports). Change it before the form is in use, if at all.

**This answer is the contact's…** marks a field as the person's name, email, phone,
business name or source. FormStudio uses these for the inbox, replies and passing
details on to other apps.

### Showing a question only after a particular answer

Select the question, tick **Only show this after a particular answer**, then choose the
earlier choice, yes/no or tick box and the answer that shows it. Hidden questions aren't
required and their answers aren't kept. Without JavaScript, everything shows and the
same rules apply when the form is sent.

## Publishing and sharing

**Publish** freezes the form as a version. Visitors only ever see published versions, and
each answer is kept with the version it was sent from, so changing the form later never
changes what earlier answers meant. **Publish changes** appears whenever the builder has
changes visitors don't see yet.

The **Share** tab has:

- **Link:** your form's own page, `https://forms.yourbusiness.com/f/<address>`.
- **Taking answers:** open or close the form.
- **Put it on your website:** a one-line script (best: it always fits the form and your
  page's background shows through), or a plain frame for site builders that strip
  scripts. In WordPress, use a Custom HTML block.
- **Address:** change the `/f/…` part. Links already shared stop working.
- **Published versions**, with how many answers each received.

Fill in answers from the address: `…/f/quote?source=newsletter` sets the field with the
key `source`. The script embed passes on the address of the page it's on, so this works
on your website too.

## Answers

The **Answers** tab opens with the last 30 days: views, answers, and the share of views
that became answers. Below it, answers are newest first; opening a new one marks it
read.

- **All, New, Starred, Done, Spam** filter the list. Search looks through every answer;
  From and To filter by date.
- **Export CSV** uses the same filters, has a column for every question the form has
  ever had, and opens cleanly in Excel.
- Each answer can be marked new, read or done, starred, given notes, or deleted. Tick
  several to change or delete them together. **Delete old…** deletes everything older
  than a number of days.
- Attached files download from the answer. They're never public.
- **Emails and passing on** shows each email, MailStudio, LedgerStudio and webhook job,
  with **Try again** for any that failed.

## Email

FormStudio sends two kinds of email, set in each form's **Settings**:

- **Tell me about new answers:** to up to 10 addresses (to start with, whoever made the
  form). Replying replies to the person who sent the form.
- **Reply to the person who sent it:** an automatic reply in Markdown, with merge fields
  like `{{name}}` and `{{answers}}`, and optionally a copy of their answers. It needs a
  field marked as their email address.

Both go through the service chosen in **Settings → Sending email**: Postmark (use a
Transactional stream, usually “outbound”), Mailgun, SMTP2GO, AuthSMTP, or any SMTP
server. If you use MailStudio, the same account and details work.

## Spam

Every form has three checks nobody notices: a hidden field that bots fill in, a signed
timing token (answers sent faster than anyone could type are spam), and a limit per
connection. Spam goes to the **Spam** folder, sends no emails, and is deleted after 30
days. **Not spam** puts an answer back in the inbox.

If spam still gets through, a form's **Settings → Spam** can add an invisible puzzle the
visitor's browser solves when they press send (no third parties), or a captcha:
Cloudflare Turnstile or hCaptcha, set up first in **Settings → Captcha**.

## Privacy

- **Keeping answers** (each form's settings): delete answers automatically after a number
  of days.
- **Settings → Privacy requests:** find someone's email address across every form,
  download everything held about them, or delete it all (answers, notes, consent records
  and files).
- Public forms set no cookies and load no tracking. View counts are daily totals only.

## Other Studio apps and webhooks

Connect MailStudio and LedgerStudio in **Settings → Studio Apps** with their address and an
API key that has write access. Then, in a form's **Settings → Pass answers on**:

- **MailStudio:** add people who tick a chosen consent box to a list.
- **LedgerStudio:** create a task (e.g. “Write a quote for {{name}}”) with their details,
  answers and a link back.
- **Webhooks:** send each answer as signed JSON to up to five addresses.

Details of every call are in [integrations.md](integrations.md).

## Users and API keys

**Users** lists who can log in. Owners add and remove people, choose who else is an
owner, and manage API keys (**Settings → API keys**). Members do everything else. There's
always at least one owner.

API keys are for scripts and other apps: send `Authorization: Bearer <key>`. A key is
shown once, when it's created. Read-only keys can't change anything.

## Running FormStudio

The installer adds a `formstudio` command on the server:

| Command | What it does |
| --- | --- |
| `formstudio status` | Is it running, and answering at its address? |
| `formstudio logs` | Follow the logs (`formstudio logs caddy` for the web server) |
| `formstudio update` | Back up, then update to the newest 1.x release. The database updates itself on start, after its own backup. |
| `formstudio backup` | Back up the database and attached files to `/opt/formstudio/backups` (also runs daily) |
| `formstudio restore backups/formstudio-….tar.gz` | Replace everything with a backup (backs up the current data first) |
| `formstudio reset-password you@example.com` | A new password for someone locked out |
| `formstudio create-api-key NAME` | An API key, from the server |

Your data is in `/opt/formstudio/data`: the database (`formstudio.db`) and attached files
(`uploads/`). Copy `/opt/formstudio/backups` somewhere else from time to time.

### Limits worth knowing

- Attached files stop being accepted past 2 GB in total; change this in the API's
  `storage` settings (`PATCH /api/v1/settings/storage`).
- Requests (including files) are limited to 25 MB by Caddy.
- One FormStudio per server, as the installer uses ports 80 and 443.
