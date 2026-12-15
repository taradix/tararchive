"""Integration tests for the borg-server service."""

from uuid import uuid4

import pytest
from pytest_xdocker.docker import docker

SSH = "ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -p 2222"


def source(service, ssh, command):
    """Run a shell command in a source container, with the source's SSH key."""
    return (
        docker.run(service.inspect["Config"]["Image"])
        .with_remove()
        .with_optionals("--network", service.network, "--entrypoint", "sh")
        .with_volume(ssh, "/root/.ssh")
        .with_env("BORG_PASSPHRASE", "test")
        .with_env("BORG_RSH", SSH)
        .with_command("-c", command)
        .execute(capture_output=True, text=True, check=False)
    )


def segments(service, path):
    """Count the data segments of a repository on the borg-server."""
    return len(docker.exec_(service.name).with_command("ls", f"{path}/data/0").execute().split())


@pytest.fixture
def repository_path():
    """Path of a new repository allowed for the source."""
    return f"/repos/source/{uuid4().hex}"


def test_source_can_create_and_list_archives(borg_server_service, source_ssh, repository_path):
    """A source should create a repository, add an archive to it, and list it."""
    repository = f"ssh://root@borg-server:2222{repository_path}"

    result = source(
        borg_server_service,
        source_ssh,
        f"borg init --make-parent-dirs -e repokey-blake2 {repository} && borg create {repository}::first /etc/hostname"
        f" && borg list --short {repository}",
    )

    assert result.stdout.split() == ["first"], result.stderr


def test_source_cannot_reach_another_repository(borg_server_service, source_ssh):
    """A source should be refused a repository outside its own path."""
    result = source(borg_server_service, source_ssh, "borg init -e repokey-blake2 ssh://root@borg-server:2222/repos/other")

    assert "Repository path not allowed" in result.stderr


def test_source_cannot_open_a_shell(borg_server_service, source_ssh):
    """A source's key should only run borg serve, not a command of its choice."""
    result = source(borg_server_service, source_ssh, f"{SSH} root@borg-server id")

    assert "uid=" not in result.stdout


def test_deletion_keeps_the_data(borg_server_service, source_ssh, repository_path):
    """Deleting an archive and compacting should keep its data segments, so the deletion can be rolled back."""
    repository = f"ssh://root@borg-server:2222{repository_path}"
    source(
        borg_server_service,
        source_ssh,
        f"borg init --make-parent-dirs -e repokey-blake2 {repository} && borg create {repository}::first /etc/hostname",
    )
    before = segments(borg_server_service, repository_path)

    source(borg_server_service, source_ssh, f"borg delete {repository}::first && borg compact {repository}")

    assert segments(borg_server_service, repository_path) >= before
