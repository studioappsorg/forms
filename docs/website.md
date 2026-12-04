# FormStudio on getstudioapps.com

Draft copy for the FormStudio page.

---

## FormStudio

**Forms for your website, kept on your own server.**

Contact forms, enquiries, quote requests, RSVPs and feedback, without paying a forms
company every month or handing them your customers' details. Free and open source.

[Install FormStudio](#install) · [Read the guide](https://github.com/gmelh/FormStudio/tree/main/docs)

### Everything you need

- **Build it in minutes.** Start from a template, drag fields into order, and see exactly
  what visitors will see as you go.
- **Put it anywhere.** A link of its own, or one line on your website: WordPress, Kirby
  or plain HTML. It always fits, and matches your colours.
- **Never miss an answer.** An email for every one, with replies going straight to the
  person who sent it, and an automatic reply for them.
- **Work through them.** An inbox with notes, stars, search and export to Excel.
- **No spam, no captchas.** Quiet checks catch bots without bothering people.
- **Private by design.** No cookies or tracking on your forms. Delete answers
  automatically, and answer privacy requests in a click.
- **Works with your Studio Apps.** Add people to a MailStudio list when they tick the box,
  or create a LedgerStudio task to write their quote.

### Nothing you don't

No per-answer pricing, no “upgrade to remove our logo”, no surveys-as-a-service. Just
forms, done well.

### Install

On a small Ubuntu or Debian server with a domain pointing at it:

```sh
curl -fsSL https://getstudioapps.com/install/formstudio | sudo bash
```

Up and running in about five minutes, with HTTPS and daily backups.

---

**Notes for the site:** the installer URL above needs serving from getstudioapps.com
(the same way MailStudio's is), pointing at the latest `install.sh` from the GitHub
release. The guide link assumes the repository is published at `github.com/gmelh/FormStudio`.
