"""Integration tests for the borgmatic service, which backs up the host."""

from subprocess import PIPE, STDOUT, Popen, run
from time import sleep

import pytest
from pytest_xdocker.docker import docker

from tararchive.testing.services import HOST_FILES


def borgmatic(service, *args):
    """Run borgmatic in the service."""
    return docker.exec_(service.name).with_command("borgmatic", *args).execute()


@pytest.fixture(scope="module", params=["volume", "local", "offsite"])
def archived_paths(request, borgmatic_service):
    """Paths in the latest archive of each repository, after a backup."""
    borgmatic(borgmatic_service, "create")
    listing = borgmatic(borgmatic_service, "list", "--repository", request.param, "--archive", "latest", "--format", "{path}{NL}")
    return listing.split()


@pytest.mark.parametrize("path", ["srv/app/.env", "home/deploy/.ssh/authorized_keys", "etc/ssh/ssh_host_ed25519_key"])
def test_borgmatic_backs_up_host_file(archived_paths, path):
    """The projects' ignored files, the deploy keys and the host keys should be archived."""
    assert path in archived_paths


def test_borgmatic_skips_bin(archived_paths):
    """Downloaded tools in a project's .bin/ should not be archived."""
    assert "srv/app/.bin/taracompose" not in archived_paths


def test_borgmatic_restores_env_in_a_new_container(compose_server, archived_paths):
    """Extracting the latest archive from a new container, as on a reinstalled host, should bring back a .env."""
    extract = "borgmatic extract --repository local --archive latest --path srv/app/.env --destination /restore"
    command = f"mkdir /restore && {extract} && cat /restore/srv/app/.env"

    result = (
        compose_server("crond: crond")
        .compose(docker)
        .run("borgmatic")
        .with_remove()
        .with_command("sh", "-c", command)
        .execute(stdout=PIPE, stderr=STDOUT, text=True)
    )

    assert HOST_FILES["srv/app/.env"].strip() in result.stdout.splitlines()



@pytest.mark.parametrize(
    "unset, configs",
    [
        ([], "local.yaml offsite.yaml"),
        (["BORGMATIC_REPOSITORY_OFFSITE"], "local.yaml"),
        (["BORGMATIC_REPOSITORY_LOCAL"], "offsite.yaml"),
        (["BORGMATIC_REPOSITORY_LOCAL", "BORGMATIC_REPOSITORY_OFFSITE"], ""),
    ],
)
def test_borgmatic_backs_up_to_each_target_set(compose_server, unset, configs):
    """Each target whose repository is set should get its config, besides the volume's."""
    command = compose_server("crond: crond").compose(docker).run("borgmatic").with_remove()
    for name in unset:
        command = command.with_env(name, "")
    result = command.with_command("sh", "-c", "echo configs: $(ls /etc/borgmatic.d)").execute(
        stdout=PIPE, stderr=STDOUT, text=True
    )

    assert f"configs: {configs}".strip() in [line.strip() for line in result.stdout.splitlines()]

def test_borgmatic_retries_while_the_borg_server_restarts(borgmatic_service, borg_server_service):
    """A backup started while the borg-server is down, as during a deploy of its host, should succeed once it is back."""
    run(["docker", "stop", borg_server_service.name], check=True)  # noqa: S603, S607
    try:
        command = docker.exec_(borgmatic_service.name).with_command("borgmatic", "create", "--repository", "offsite")
        backup = Popen(list(command), stdout=PIPE, stderr=STDOUT, text=True)  # noqa: S603
        sleep(5)
    finally:
        run(["docker", "start", borg_server_service.name], check=True)  # noqa: S603, S607

    output, _ = backup.communicate(timeout=120)

    assert backup.returncode == 0, output
