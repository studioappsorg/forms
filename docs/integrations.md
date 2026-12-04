# Integrations

FormStudio passes answers on in three ways, each chosen per form under **Settings → Pass
answers on**. Each one runs as its own background job: if one fails (a service is down, a
key is revoked), the others and the answer itself are unaffected, and it retries on its own
(after 1 minute, then 5, 30, 2 hours, 6 and 12). Every answer shows what happened under
**Emails and passing on**, with **Try again** for anything that failed.

Every call to MailStudio or LedgerStudio carries:

- `Authorization: Bearer <API key>`: a key created in that app, with write access;
- `Idempotency-Key: <job id>`: so a retry after a lost reply never creates a second copy.

Connect the apps in **Settings → Studio Apps** (their address and an API key).
**Save and check** calls `GET /api/v1/me` and expects `{"name": …, "scopes": ["read", "write"]}`.

## MailStudio: add someone to a list

When a form's chosen consent field is ticked and there's an email address (a field marked
as the contact's email), FormStudio:

1. looks the address up: `GET /api/v1/contacts?email=<address>&limit=1`;
2. if found, subscribes them: `POST /api/v1/lists/{list_id}/members`
   ```json
   {"contact_ids": ["ctc_…"], "consent": {"source": "FormStudio: Quote request, ticked “Send me news”", "ip": "203.0.113.9"}}
   ```
3. if not, creates them on the list: `POST /api/v1/contacts`
   ```json
   {"email": "ann@example.com", "first_name": "Ann", "last_name": "Lee", "lists": ["lst_…"],
    "consent": {"source": "FormStudio: …", "ip": "203.0.113.9"}}
   ```

The list picker uses `GET /api/v1/lists?limit=200`.

These are MailStudio's existing endpoints. They subscribe people straight away, also on
double opt-in lists, with the tick recorded as their consent. **Suggested for MailStudio:**
one `POST /api/v1/lists/{list_id}/subscribe` taking `{email, first_name, last_name, consent}`
that finds or creates the contact and, on double opt-in lists, sends the confirmation email
instead. FormStudio would then make one call.

## LedgerStudio: create a task

**LedgerStudio needs this endpoint.** Until it exists, these jobs wait and retry with
“This LedgerStudio can't take tasks yet”.

`POST /api/v1/tasks`

```json
{
  "title": "Write a quote for Ann Lee",
  "notes": "Sent with “Quote request” on 2026-11-17.\n\n**What do you need?** A new project\n\n**Tell us about it:** A deck out the back",
  "contact": {"name": "Ann Lee", "email": "ann@example.com", "phone": "0412 345 678", "company": ""},
  "link": "https://forms.example.com/forms/frm_…/submissions?open=sub_…",
  "source": {"app": "FormStudio", "form_id": "frm_…", "submission_id": "sub_…"}
}
```

- `title`: from the form's task setting, with merge fields filled in (up to 250 characters).
- `notes`: Markdown: when it was sent, then each answered question.
- `contact`: any of the four may be empty. LedgerStudio could match `email` to an existing
  contact, or offer to create one.
- `link`: opens the answer in FormStudio.
- `source`: for showing where the task came from, and for not creating it twice.

Expected reply: `201` with `{"id": "tsk_…", …}`. With the same `Idempotency-Key` within 24
hours, LedgerStudio should return the first reply instead of creating a second task, as
MailStudio does. `401`/`403` and `5xx` are retried; other `4xx` fail for good.

## Webhooks

Each answer is sent to each of the form's webhook addresses (up to five) as JSON:

`POST <your address>`

```json
{
  "event": "submission.created",
  "form": {"id": "frm_…", "name": "Quotes", "slug": "quotes", "title": "Quote request"},
  "submission": {
    "id": "sub_…",
    "created_at": "2026-11-17T07:56:16.152Z",
    "version": 3,
    "answers": {"name": "Ann Lee", "email": "ann@example.com", "attachments": [{"id": "fil_…", "name": "plan.pdf", "size": 48213, "type": "application/pdf"}]},
    "questions": [{"key": "name", "label": "Your name", "type": "short_text"}],
    "contact": {"name": "Ann Lee", "email": "ann@example.com"}
  }
}
```

Headers:

| Header | |
| --- | --- |
| `X-FormStudio-Event` | `submission.created` (or `test`, from **Send a test**) |
| `X-FormStudio-Delivery` | The delivery's ID; the same on every retry |
| `X-FormStudio-Signature` | `t=<unix time>,v1=<hex HMAC-SHA256>` |

To check a delivery, compute HMAC-SHA256 of `<t>.<raw body>` with the webhook's secret
(shown in the form's settings, starting `whsec_`) and compare it with `v1`. Refuse ones
where `t` is more than a few minutes old.

```python
import hashlib, hmac, time

def valid(secret: str, header: str, body: bytes) -> bool:
    parts = dict(p.split("=", 1) for p in header.split(","))
    expected = hmac.new(secret.encode(), f"{parts['t']}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts["v1"]) and abs(time.time() - int(parts["t"])) < 300
```

Reply with any `2xx` to accept. `408`, `425`, `429` and `5xx` (and no answer) are retried;
other replies fail for good. Files aren't included: their IDs are, and they can be
downloaded with an API key from
`GET /api/v1/forms/{form_id}/submissions/{submission_id}/files/{file_id}`.
