#!/bin/sh
# Saves a fake host's secrets with scripts/save-secrets, wipes them, and
# restores them with scripts/restore-secrets.
set -eu
host=tararchive-secrets-test
work=$(mktemp -d)
trap 'docker rm -f $host >/dev/null; rm -rf "$work"' EXIT

docker run -d --name $host alpine:3.23 sleep infinity >/dev/null
docker exec $host sh -ec '
    apk add --no-cache git sudo tar >/dev/null
    adduser -D deploy
    mkdir -p /srv/app/.bin /home/deploy/.ssh /etc/ssh
    git init -q /srv/app
    printf ".env\n.bin/\nsettings.txt\n" > /srv/app/.gitignore
    echo SECRET=1 > /srv/app/.env
    echo tool > /srv/app/.bin/taramatic
    echo dyndns > /srv/app/settings.txt
    echo key > /home/deploy/.ssh/authorized_keys
    echo hostkey > /etc/ssh/ssh_host_ed25519_key
    chown -R deploy: /srv/app /home/deploy/.ssh
    chmod 600 /srv/app/.env /etc/ssh/ssh_host_ed25519_key'

mkdir "$work/bin"
cat > "$work/bin/ssh" <<'FAKE'
#!/bin/sh
shift
exec docker exec -i tararchive-secrets-test "$@"
FAKE
cat > "$work/bin/gpg" <<'FAKE'
#!/bin/sh
exec /usr/bin/gpg --batch --yes --pinentry-mode loopback --passphrase test "$@"
FAKE
chmod +x "$work/bin/"*
scripts=$PWD/scripts

cd "$work"
PATH=$work/bin:$PATH GNUPGHOME=$work "$scripts/save-secrets" $host >/dev/null 2>&1
docker exec $host rm -rf /srv/app/.env /srv/app/settings.txt /srv/app/.bin /home/deploy/.ssh /etc/ssh/ssh_host_ed25519_key
PATH=$work/bin:$PATH GNUPGHOME=$work "$scripts/restore-secrets" $host $host-secrets-*.tgz.gpg 2>/dev/null

fail=0
check() {
    if docker exec $host sh -c "$2"; then echo "ok: $1"; else echo "FAIL: $1"; fail=1; fi
}
check ".env is restored, owned by deploy, mode 600" '[ "$(stat -c "%U %a" /srv/app/.env)" = "deploy 600" ]'
check "other ignored files are restored" 'grep -q dyndns /srv/app/settings.txt'
check "authorized_keys is restored" 'grep -q key /home/deploy/.ssh/authorized_keys'
check "host keys are restored" 'grep -q hostkey /etc/ssh/ssh_host_ed25519_key'
check ".bin is skipped" '[ ! -e /srv/app/.bin ]'
exit $fail
