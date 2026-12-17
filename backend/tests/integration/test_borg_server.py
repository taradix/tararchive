"""Integration tests for the borg-server service."""

from uuid import uuid4

import pytest


@pytest.fixture
def repository_path():
    """Path of a new repository allowed for the source."""
    return f"/repositories/source/{uuid4().hex}"


def test_source_can_create_and_list_archives(borg_server, repository_path):
    """A source should create a repository, add an archive to it, and list it."""
    repository = borg_server.url(repository_path)

    result = borg_server.source(
        f"borg init --make-parent-dirs -e repokey-blake2 {repository} && borg create {repository}::first /etc/hostname"
        f" && borg list --short {repository}",
    )

    assert result.stdout.split() == ["first"], result.stderr


def test_source_cannot_reach_another_repository(borg_server):
    """A source should be refused a repository outside its own path."""
    result = borg_server.source(f"borg init -e repokey-blake2 {borg_server.url('/repositories/other')}", check=False)

    assert "Repository path not allowed" in result.stderr


def test_source_cannot_open_a_shell(borg_server):
    """A source's key should only run borg serve, not a command of its choice."""
    result = borg_server.source(f"{borg_server.rsh} root@borg-server id", check=False)

    assert result.returncode != 255, result.stderr
    assert "uid=" not in result.stdout


def test_deletion_keeps_the_data(borg_server, repository_path):
    """Deleting an archive and compacting should keep its data segments, so the deletion can be rolled back."""
    repository = borg_server.url(repository_path)
    borg_server.source(f"borg init --make-parent-dirs -e repokey-blake2 {repository} && borg create {repository}::first /etc/hostname")
    before = borg_server.segments(repository_path)

    borg_server.source(f"borg delete {repository}::first && borg compact {repository}")

    assert borg_server.segments(repository_path) >= before
