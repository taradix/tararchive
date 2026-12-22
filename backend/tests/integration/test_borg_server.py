"""Integration tests for the borg-server service."""

from tararchive.testing.borg import wait_healthy


def test_source_can_create_and_list_archives(borg_server, repository_path):
    """A source should create a repository, add an archive to it, and list it."""
    borg_server.create_archive(repository_path)

    result = borg_server.source(f"borg list --short {borg_server.url(repository_path)}")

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
    borg_server.create_archive(repository_path)
    repository = borg_server.url(repository_path)
    before = borg_server.segments(repository_path)

    borg_server.source(f"borg delete {repository}::first && borg compact {repository}")

    assert borg_server.segments(repository_path) >= before


def test_source_removes_a_lock_left_by_a_dead_server(borg_server, repository_path):
    """A lock left by a borg serve that died, as when its container is recreated, should not block the next source."""
    borg_server.create_archive(repository_path)
    lock = f"{repository_path}/lock"
    borg_server.leave_lock(lock, '{"exclusive": [["borg-server", 999999, 0]]}', "borg-server.999999-0")

    result = borg_server.source(f"borg list --short {borg_server.url(repository_path)}", check=False)

    assert result.stdout.split() == ["first"], result.stderr


def test_borg_server_is_healthy(borg_server_service):
    """The borg-server should report healthy once sshd listens, so a deploy can wait for it."""
    assert wait_healthy(borg_server_service) == "healthy"
