"""Integration tests for the borgmatic service, which backs up the host."""

from subprocess import PIPE, STDOUT

import pytest
from pytest_xdocker.docker import docker

from tararchive.testing.services import HOST_FILES


def borgmatic(service, *args):
    """Run borgmatic in the service."""
    return docker.exec_(service.name).with_command("borgmatic", *args).execute()


@pytest.fixture(scope="module")
def archived_paths(borgmatic_service):
    """Paths in the latest archive of the local repository, after a backup."""
    borgmatic(borgmatic_service, "create")
    listing = borgmatic(borgmatic_service, "list", "--repository", "local", "--archive", "latest", "--format", "{path}{NL}")
    return listing.split()


@pytest.mark.parametrize("path", ["srv/app/.env", "home/deploy/.ssh/authorized_keys", "etc/ssh/ssh_host_ed25519_key"])
def test_borgmatic_backs_up_host_file(archived_paths, path):
    """The projects' ignored files, the deploy keys and the host keys should be archived."""
    assert path in archived_paths


def test_borgmatic_skips_bin(archived_paths):
    """Downloaded tools in a project's .bin/ should not be archived."""
    assert "srv/app/.bin/taramatic" not in archived_paths


def test_borgmatic_backs_up_offsite(borgmatic_service, archived_paths):
    """The offsite repository should get an archive too."""
    listing = borgmatic(borgmatic_service, "repo-list", "--repository", "offsite", "--short")

    assert listing.split()


def test_borgmatic_restores_env_in_a_new_container(compose_server, archived_paths):
    """Extracting the latest archive from a new container, as on a reinstalled host, should bring back a .env."""
    extract = "borgmatic extract --repository local --archive latest --path srv/app/.env --destination /restore"
    command = f"mkdir /restore && {extract} >/dev/null 2>&1 && cat /restore/srv/app/.env"

    result = (
        compose_server("crond: crond")
        .compose(docker)
        .run("borgmatic")
        .with_remove()
        .with_command("sh", "-c", command)
        .execute(stdout=PIPE, stderr=STDOUT, text=True)
    )

    assert HOST_FILES["srv/app/.env"].strip() in result.stdout.splitlines()
