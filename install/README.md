# Installing Forms

On a fresh Ubuntu or Debian server (a $5–6 a month VPS is plenty), with a domain or subdomain
(for example `forms.yourbusiness.com`) whose A record points at the server:

```sh
curl -fsSL https://getstudioapps.com/forms | sudo bash
```

It asks for the address, then installs Docker and the server's shared Caddy (the `studioapps`
command, from [studio-edge](https://github.com/studioappsorg/studio-edge)), which holds ports 80
and 443 and gets and renews each Studio app's HTTPS certificate. Forms runs behind it, so
other Studio apps can share the server. It also adds a `forms` command and a daily backup.
Open the address: the first person to sign up becomes the owner.

Run it again any time to change the address or repair an install; your data is kept.

To run Forms with the other Studio apps behind one sign-in, install
[StudioHub](https://getstudioapps.com/hub) instead and add Forms from Account > Apps.

## The `forms` command

```
forms status                   Is it running? And what the shared Caddy serves
forms logs [app|caddy|access]  Follow the app's log, the shared Caddy's, or the access log
forms update                   Get the latest version (backs up first)
forms backup                   Back up now (daily backups keep two weeks)
forms restore FILE             Put a backup back
forms restart                  After editing .env
forms reset-password EMAIL     For someone who's locked out
forms create-api-key NAME           An API key, e.g. for Pages to list your forms
forms uninstall                Stop it and take its site off the shared Caddy (data kept)
```

The shared Caddy has its own command: `studioapps sites`, `studioapps edge status`.

## Options

`--domain`, `--email` (for the certificate), `--dir` (default `/opt/studioapps/forms`),
`--image`, `--edge-script FILE` (the shared Caddy's script from a file), `--caddy-extra TEXT`
(extra lines for Forms's site), `--yes` (no questions), `--skip-dns-check`, `--dry-run`
(write the files only).

## Testing the installer

`install/server-test.sh` runs the real installer against Docker and the shared Caddy on a
throwaway VM (it takes over ports 80 and 443): a fresh install, backup and restore (with attached files), running it
again, sharing the server with another app, uninstalling, and something else holding port 443.

```sh
docker build -f server/Dockerfile -t forms-test .
sudo install/server-test.sh --image forms-test --i-understand
```
