"""Integration tests for scripts/save-secrets and scripts/restore-secrets."""

import os
from subprocess import CalledProcessError, run
from uuid import uuid4

import pytest
from pytest_xdocker.docker import docker

HOST_SETUP = """
apk add --no-cache git sudo tar >/dev/null
adduser -D deploy
mkdir -p /srv/app/.bin /home/deploy/.ssh /etc/ssh
git init -q /srv/app
printf '.env\\n.bin/\\nsettings.txt\\n' > /srv/app/.gitignore
echo SECRET=1 > /srv/app/.env
echo tool > /srv/app/.bin/taramatic
echo dyndns > /srv/app/settings.txt
echo key > /home/deploy/.ssh/authorized_keys
echo hostkey > /etc/ssh/ssh_host_ed25519_key
chown -R deploy: /srv/app /home/deploy/.ssh
chmod 600 /srv/app/.env /etc/ssh/ssh_host_ed25519_key
"""

HOST_WIPE = "rm -rf /srv/app/.env /srv/app/settings.txt /srv/app/.bin /home/deploy/.ssh /etc/ssh/ssh_host_ed25519_key"


def fake_bin(path, ssh):
    """Directory with a fake ssh, running `ssh`, and a gpg that doesn't prompt."""
    path.mkdir()
    (path / "ssh").write_text(f'#!/bin/sh\nshift\n{ssh}\n')
    (path / "gpg").write_text('#!/bin/sh\nexec /usr/bin/gpg --batch --yes --pinentry-mode loopback --passphrase test "$@"\n')
    for tool in path.iterdir():
        tool.chmod(0o755)
    return path


def script(request, name, *args, bin_dir, cwd):
    """Run a script from scripts/, with the fake tools first in PATH."""
    path = request.config.rootpath.parent / "scripts" / name
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "GNUPGHOME": str(cwd)}
    return run([path, *args], env=env, cwd=cwd, capture_output=True, text=True, check=False)  # noqa: S603


def host_sh(host, command):
    """Run a shell command on the fake host."""
    return docker.exec_(host).with_command("sh", "-c", command).execute()


@pytest.fixture(scope="module")
def host():
    """Fake host, a container with a project's secrets."""
    name = f"tararchive-secrets-{uuid4().hex[:8]}"
    docker.run("alpine:3.23").with_detach().with_name(name).with_command("sleep", "infinity").execute()
    try:
        host_sh(name, HOST_SETUP)
        yield name
    finally:
        docker.remove(name).with_optionals("--force").execute()


@pytest.fixture(scope="module")
def restored_host(host, request, tmp_path_factory):
    """Fake host whose secrets were saved, wiped, then restored."""
    work = tmp_path_factory.mktemp("secrets")
    bin_dir = fake_bin(work / "bin", f'exec docker exec -i {host} "$@"')
    script(request, "save-secrets", host, bin_dir=bin_dir, cwd=work)
    host_sh(host, HOST_WIPE)
    (saved,) = work.glob("*.tgz.gpg")
    script(request, "restore-secrets", host, saved.name, bin_dir=bin_dir, cwd=work)
    return host


def test_restore_secrets_env_owner_and_mode(restored_host):
    """A restored .env should be owned by deploy, with mode 600."""
    assert host_sh(restored_host, "stat -c '%U %a' /srv/app/.env").strip() == "deploy 600"


def test_restore_secrets_other_ignored_files(restored_host):
    """Other files that the project ignores in git should be restored."""
    assert host_sh(restored_host, "cat /srv/app/settings.txt").strip() == "dyndns"


def test_restore_secrets_authorized_keys(restored_host):
    """The deploy user's authorized_keys should be restored."""
    assert host_sh(restored_host, "cat /home/deploy/.ssh/authorized_keys").strip() == "key"


def test_restore_secrets_host_keys(restored_host):
    """The host's SSH keys should be restored."""
    assert host_sh(restored_host, "cat /etc/ssh/ssh_host_ed25519_key").strip() == "hostkey"


def test_save_secrets_skips_bin(restored_host):
    """Downloaded tools in .bin/ should not be saved."""
    with pytest.raises(CalledProcessError):
        host_sh(restored_host, "test -e /srv/app/.bin")


@pytest.fixture
def failed_save(request, tmp_path):
    """Directory where save-secrets ran against a host side that fails, and its result."""
    bin_dir = fake_bin(tmp_path / "bin", "exit 1")
    return tmp_path, script(request, "save-secrets", "host", bin_dir=bin_dir, cwd=tmp_path)


def test_save_secrets_fails_when_the_host_fails(failed_save):
    """save-secrets should exit non-zero when the host side fails."""
    _, result = failed_save

    assert result.returncode != 0


def test_save_secrets_failure_leaves_no_file(failed_save):
    """save-secrets should not leave an encrypted file when the host side fails."""
    work, _ = failed_save

    assert list(work.glob("*.gpg")) == []
