"""Integration tests for the borg-exporter service."""

from time import time
from uuid import uuid4

from pytest_xdocker.docker import docker


def test_exporter_reports_the_last_backup_of_each_repository(borg_exporter, borg_server, repository_path):
    """A source's new archive should be its repository's last backup."""
    before = time()
    borg_server.create_archive(repository_path)

    project = repository_path.rsplit("/", 1)[-1]
    assert borg_exporter.value("borg_last_backup_timestamp", source="source", project=project) >= before


def test_exporter_reports_the_size_of_each_repository(borg_exporter, borg_server, repository_path):
    """A repository with an archive should have data."""
    borg_server.create_archive(repository_path)

    project = repository_path.rsplit("/", 1)[-1]
    assert borg_exporter.value("borg_repository_size_bytes", source="source", project=project) > 0


def test_exporter_escapes_repository_names(borg_exporter, borg_server_service):
    """A quote in a repository's name, which sources choose, should come back unchanged from the metrics."""
    name = f'quote"{uuid4().hex}'
    path = f"/repositories/source/{name}"
    docker.exec_(borg_server_service.name).with_command("sh", "-c", f"mkdir -p '{path}' && touch '{path}/transactions'").execute()

    assert borg_exporter.value("borg_last_backup_timestamp", source="source", project=name) is not None
