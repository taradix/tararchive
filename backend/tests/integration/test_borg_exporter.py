"""Integration tests for the borg-exporter service."""

from time import time
from urllib.request import urlopen
from uuid import uuid4

from pytest_xdocker.docker import docker


def scrape(service):
    """Return the exporter's samples, by name and labels."""
    with urlopen(f"http://{service.ip}:9996/metrics") as response:
        lines = response.read().decode().splitlines()
    return dict(line.rsplit(" ", 1) for line in lines if line and not line.startswith("#"))


def create_archive(borg_server, repository_path):
    """Create a repository at repository_path, with an archive, as a source does."""
    repository = borg_server.url(repository_path)
    borg_server.source(f"borg init --make-parent-dirs -e repokey-blake2 {repository} && borg create {repository}::first /etc/hostname")


def test_exporter_reports_the_last_backup_of_each_repository(borg_exporter_service, borg_server, repository_path):
    """A source's new archive should be its repository's last backup."""
    before = time()
    create_archive(borg_server, repository_path)

    metrics = scrape(borg_exporter_service)

    project = repository_path.rsplit("/", 1)[-1]
    assert float(metrics[f'borg_last_backup_timestamp{{source="source",project="{project}"}}']) >= before


def test_exporter_reports_the_size_of_each_repository(borg_exporter_service, borg_server, repository_path):
    """A repository with an archive should have data."""
    create_archive(borg_server, repository_path)

    metrics = scrape(borg_exporter_service)

    project = repository_path.rsplit("/", 1)[-1]
    assert int(metrics[f'borg_repository_size_bytes{{source="source",project="{project}"}}']) > 0


def test_exporter_escapes_repository_names(borg_exporter_service, borg_server_service):
    """A quote in a repository's name, which sources choose, should not break the metrics."""
    name = f'quote"{uuid4().hex}'
    docker.exec_(borg_server_service.name).with_command("sh", "-c", f"mkdir -p '/repositories/source/{name}' && touch '/repositories/source/{name}/transactions'").execute()

    metrics = scrape(borg_exporter_service)

    escaped = name.replace('"', '\\"')
    assert f'borg_last_backup_timestamp{{source="source",project="{escaped}"}}' in metrics
