#!/bin/sh
set -eu
apk add --no-cache openssh-server >/dev/null
[ -f /keys/ssh_host_ed25519_key ] || ssh-keygen -q -t ed25519 -N '' -f /keys/ssh_host_ed25519_key
install -m 600 /authorized_keys /etc/ssh/authorized_keys
exec /usr/sbin/sshd -D -e -f /etc/borg-server/sshd_config
