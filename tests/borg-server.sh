#!/bin/sh
# Starts borg-server in a scratch project and checks what a source's key can do.
set -eu
cd "$(dirname "$0")/.."
image=$(sed -n 's/^ *image: *//p' compose.yml)
work=$(mktemp -d)
export COMPOSE_PROJECT_NAME=tararchive-test BACKUP_HOST=mx TEST_AUTHORIZED_KEYS="$work/authorized_keys"
compose() { docker compose -f compose.yml -f tests/compose.test.yml "$@"; }
trap 'compose down -v >/dev/null 2>&1' EXIT

mkdir -m 700 "$work/ssh"
ssh-keygen -q -t ed25519 -N '' -f "$work/ssh/id_ed25519"
echo "restrict,command=\"borg serve --append-only --restrict-to-path /repos/source\" $(cat "$work/ssh/id_ed25519.pub")" > "$work/authorized_keys"
compose up -d --wait borg-server >/dev/null
until compose logs borg-server | grep -q 'Server listening'; do sleep 1; done

client() {
    docker run --rm --network tararchive-test_default -v "$work/ssh:/root/.ssh" -e BORG_PASSPHRASE=test \
        -e BORG_RSH='ssh -o StrictHostKeyChecking=accept-new -p 2222' --entrypoint sh "$image" -c "$1"
}
repo=ssh://root@borg-server:2222/repos/source

client "borg init -e repokey-blake2 $repo && borg create $repo::first /etc/hostname"
client "borg list --short $repo" | grep -qx first
echo "ok: a source can create and list its archives"

client "borg init -e repokey-blake2 ssh://root@borg-server:2222/repos/other" 2>&1 | grep -q 'Repository path not allowed'
echo "ok: a source can't reach another repository"

if client "ssh -p 2222 root@borg-server id" 2>&1 | grep -q 'uid='; then exit 1; fi
echo "ok: a source can't open a shell"

segments=$(compose exec -T borg-server sh -c 'ls /repos/source/data/0 | wc -l')
client "borg delete $repo::first"
[ "$(compose exec -T borg-server sh -c 'ls /repos/source/data/0 | wc -l')" -ge "$segments" ]
echo "ok: a deletion keeps the data, so it can be rolled back"
