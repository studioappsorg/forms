#!/usr/bin/env bash
# Runs the real installer against Docker and the shared Caddy (studio-edge).
#
#   sudo install/server-test.sh --image IMAGE --i-understand [--edge-script FILE]
#
# It takes over ports 80 and 443, the studioapps network, the forms compose project and
# /usr/local/bin/{forms,studioapps}, so run it only on a throwaway VM, never on a server in
# use. IMAGE is a Forms image to install (for example ghcr.io/studioappsorg/forms:0.11.0,
# or one built from this repo with: docker build -f server/Dockerfile -t forms-test .).
# The caddy:2.10 image must be available.
#
# Sites are served with Caddy's own certificate authority ("tls internal"), so nothing here
# needs a real domain or Let's Encrypt.
#
# Copyright (c) 2026 Gavin Melhuish
# MIT License; see LICENSE in the project root.
# SPDX-License-Identifier: MIT
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
INSTALLER="$HERE/install.sh"
IMAGE=""; EDGE_SCRIPT=""; SURE=0
while [ $# -gt 0 ]; do
  case $1 in
    --image) IMAGE=$2; shift 2 ;;
    --edge-script) EDGE_SCRIPT=$2; shift 2 ;;
    --i-understand) SURE=1; shift ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done
[ -n "$IMAGE" ] || { echo "Give the Forms image to install: --image IMAGE" >&2; exit 2; }
[ "$SURE" = 1 ] || { echo "This takes over Docker, ports 80/443 and /usr/local/bin. Add --i-understand on a throwaway VM." >&2; exit 2; }
[ "$(id -u)" = 0 ] || { echo "Run it as root (sudo)." >&2; exit 2; }

WORK=$(mktemp -d)
export STUDIOAPPS_EDGE_DIR="$WORK/edge"
export FORMS_SKIP_INTERNET_CHECK=1 FORMS_HTTPS_WAIT=2
DIR="$WORK/forms"
DB="$DIR/data/forms.db"
PASSED=0

ok() { PASSED=$((PASSED + 1)); printf '  \033[32mok\033[0m %s\n' "$*"; }
bad() { printf '  \033[31mFAILED\033[0m %s\n' "$*" >&2; exit 1; }

reset_server() {
  docker rm -f studioapps-edge t-other t-squatter >/dev/null 2>&1 || true
  docker ps -aq --filter "label=com.docker.compose.project=forms" | xargs -r docker rm -f >/dev/null 2>&1 || true
  docker network rm studioapps forms_default >/dev/null 2>&1 || true
  rm -rf "${WORK:?}/edge" "${WORK:?}/forms"
  rm -f /usr/local/bin/forms /usr/local/bin/studioapps /etc/cron.daily/forms-backup
}
trap 'reset_server; rm -rf "${WORK:?}"' EXIT

edge_args=()
[ -n "$EDGE_SCRIPT" ] && edge_args=(--edge-script "$EDGE_SCRIPT")
install_new() {
  bash "$INSTALLER" --domain forms.test --yes --skip-dns-check --dir "$DIR" --image "$IMAGE" \
    --caddy-extra "tls internal" "${edge_args[@]}"
}
# What https://HOST answers on this machine (127.0.0.1).
answer() { curl -sk --noproxy '*' --max-time 5 --resolve "$1:443:127.0.0.1" "https://$1${2:-/api/v1/health}"; }
wait_answer() {
  local _
  for _ in $(seq 1 30); do answer "$1" | grep -q "${2:-\"status\":\"ok\"}" && return 0; sleep 1; done
  return 1
}
other_app() { # another Studio app on the shared Caddy, at other.test
  docker rm -f t-other >/dev/null 2>&1 || true
  docker run -d --name t-other --network studioapps --network-alias other-app caddy:2.10 \
    caddy respond --listen :8080 "the other app" >/dev/null
  printf 'other.test {\n\timport studio other\n\ttls internal\n\treverse_proxy other-app:8080\n}\n' >"$WORK/other.caddy"
  studioapps site add other --file "$WORK/other.caddy" >/dev/null
}

reset_server
mkdir -p "$WORK"

echo "A fresh install"
install_new >"$WORK/out.log" 2>&1 || { tail -20 "$WORK/out.log"; bad "the installer failed"; }
wait_answer forms.test || bad "https://forms.test didn't answer"
ok "answers at https://forms.test through the shared Caddy"
grep -q '^  caddy:' "$DIR/compose.yml" && bad "compose.yml has its own Caddy"
docker ps --format '{{.Names}} {{.Ports}}' | grep -v studioapps-edge | grep -q ':443->' && bad "something other than the shared Caddy holds 443"
ok "no Caddy of its own; only the shared Caddy holds ports 80 and 443"
studioapps sites | grep -q 'forms .*forms.test .*forms-app:8080' || bad "studioapps sites doesn't list it"
ok "studioapps sites lists it"
[ "$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' forms-app-1 | sed -n 's/^FORMS_TRUSTED_PROXIES=//p')" = "172.31.250.2" ] \
  || bad "the app doesn't trust only the shared Caddy"
ok "trusts forwarded addresses from 172.31.250.2 only"
answer forms.test /setup | grep -q '<title>Forms</title>' || bad "the web app doesn't load"
ok "the web app loads"
[ -f "$DB" ] || bad "the account's database isn't at $DB"
ok "the database is data/forms.db"

echo "Backing up and restoring"
# An attached file, so the backup must hold uploads/ too.
mkdir -p "$DIR/data/uploads/frm_test" && echo plan >"$DIR/data/uploads/frm_test/plan.pdf" && chown -R 10001:10001 "$DIR/data/uploads"
forms backup >"$WORK/out.log" 2>&1 || { cat "$WORK/out.log"; bad "backup failed"; }
backup_file=$(find "$DIR/backups" -name 'forms-*.tar.gz' | head -n 1)
if [ -z "$backup_file" ] || ! tar -tzf "$backup_file" | grep -q 'uploads/frm_test/plan.pdf'; then bad "the backup has no attached files"; fi
ok "a backup holds the database and the attached files"
rm -rf "$DIR/data/uploads/frm_test"
echo restore | forms restore "$backup_file" >"$WORK/out.log" 2>&1 || { tail -20 "$WORK/out.log"; bad "restore failed"; }
wait_answer forms.test || bad "it doesn't answer after restoring"
[ -f "$DIR/data/uploads/frm_test/plan.pdf" ] || bad "restoring didn't bring the attached file back"
ok "restores the database and the files, and answers again"

echo "Running it again"
db_before=$(stat -c %i "$DB")
install_new >"$WORK/out.log" 2>&1 || { tail -20 "$WORK/out.log"; bad "the second run failed"; }
wait_answer forms.test || bad "it stopped answering after a second run"
[ "$(stat -c %i "$DB")" = "$db_before" ] || bad "the second run replaced the data"
ok "a second run keeps the data and keeps answering"

echo "Sharing the server"
other_app
wait_answer other.test "the other app" || bad "the other app doesn't answer"
wait_answer forms.test || bad "Forms stopped answering when another app joined"
ok "another app and Forms both answer, at their own addresses"
install_new >"$WORK/out.log" 2>&1 || { tail -20 "$WORK/out.log"; bad "re-running beside another app failed"; }
wait_answer other.test "the other app" || bad "re-running Forms's installer broke the other app"
ok "re-running Forms's installer leaves the other app alone"

echo "Uninstalling"
echo uninstall | forms uninstall >"$WORK/out.log" 2>&1 || { tail -20 "$WORK/out.log"; bad "uninstall failed"; }
studioapps sites | grep -q '^forms ' && bad "the site is still on the shared Caddy"
[ -f "$DB" ] || bad "uninstall deleted the data"
wait_answer other.test "the other app" || bad "uninstalling Forms broke the other app"
ok "takes the site off, keeps the data, and the other app carries on"

echo "Something else on port 443"
reset_server
mkdir -p "$WORK"
docker run -d --name t-squatter -p 443:443 caddy:2.10 caddy respond --listen :443 squatter >/dev/null
if install_new >"$WORK/out.log" 2>&1; then bad "the installer should have stopped"; fi
grep -q "t-squatter is using ports 80 and 443" "$WORK/out.log" || { tail -20 "$WORK/out.log"; bad "it didn't name what holds the port"; }
[ ! -f "$DIR/compose.yml" ] || bad "it went ahead and wrote the setup"
ok "stops, names the container holding the port, and changes nothing"

printf '\n\033[32m%s checks passed\033[0m\n' "$PASSED"
