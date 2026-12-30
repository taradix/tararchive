"""Integration tests for the borg-exporter service."""

import re
from time import time
from uuid import uuid4

from pytest_xdocker.docker import docker

from tararchive.testing.borg import wait_healthy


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
    docker.exec_(borg_server_service.name).with_command(
        "sh", "-c", f"mkdir -p '{path}' && touch '{path}/transactions'"
    ).execute()

    assert borg_exporter.value("borg_last_backup_timestamp", source="source", project=name) is not None


def test_exporter_reports_each_expected_backup(borg_exporter, expected_backups):
    """A line of the expected backups should come back as an expected backup, even without its repository."""
    project = uuid4().hex
    expected_backups.write_text(f"source/{project}\n")

    assert borg_exporter.value("borg_expected_backup", source="source", project=project) == 1


def test_exporter_reports_the_metrics_of_the_alert_rules(
    borg_exporter, borg_server, expected_backups, repository_path, request
):
    """Every metric the alert rules use should be one the exporter reports, so renaming one fails here."""
    project = repository_path.rsplit("/", 1)[-1]
    expected_backups.write_text(f"source/{project}\n")
    borg_server.create_archive(repository_path)
    rules = request.config.rootpath.parent / "prometheus" / "rules" / "tararchive.yml"

    for name in set(re.findall(r"\bborg_\w+", rules.read_text())):
        assert borg_exporter.value(name, source="source", project=project) is not None, name


def test_borg_exporter_is_healthy(borg_exporter_service):
    """The borg-exporter should report healthy once it serves metrics, so a deploy can wait for it."""
    assert wait_healthy(borg_exporter_service) == "healthy"
