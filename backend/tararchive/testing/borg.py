"""Borg server and exporter fixtures."""

from pathlib import Path
from time import monotonic, sleep
from urllib.request import urlopen

import pytest
from attrs import define
from prometheus_client.parser import text_string_to_metric_families
from pytest_xdocker.docker import DockerContainer, docker


def wait_healthy(service, timeout=60):
    """Return the health status of the service once it is no longer starting, or after timeout seconds."""
    deadline = monotonic() + timeout
    while (status := service.inspect["State"]["Health"]["Status"]) == "starting" and monotonic() < deadline:
        sleep(1)
    return status


@define
class BorgServer:
    """Borg server service, reached with a source's SSH key."""

    service: DockerContainer
    ssh: Path

    @property
    def port(self):
        """Port of the borg-server on the compose network."""
        return self.service.exposed_port

    @property
    def rsh(self):
        """SSH command to the borg-server, trusting any host key."""
        return f"ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -p {self.port}"

    def url(self, path):
        """Return the URL of the repository at path."""
        return f"ssh://root@borg-server:{self.port}{path}"

    def source(self, command, check=True):
        """Run a shell command in a source container, with the source's SSH key."""
        return (
            docker.run(self.service.inspect["Config"]["Image"])
            .with_remove()
            .with_optionals("--network", self.service.network, "--entrypoint", "sh")
            .with_volume(self.ssh, "/root/.ssh")
            .with_env("BORG_PASSPHRASE", "test")
            .with_env("BORG_RSH", self.rsh)
            .with_command("-c", command)
            .execute(capture_output=True, text=True, check=check)
        )

    def create_archive(self, path):
        """Create a repository at path, with an archive named first, as a source does."""
        repository = self.url(path)
        return self.source(f"borg init --make-parent-dirs -e repokey-blake2 {repository} && borg create {repository}::first /etc/hostname")

    def known_hosts(self):
        """Return the borg-server's host keys, as ssh-keyscan writes them for known_hosts."""
        return (
            docker.run(self.service.inspect["Config"]["Image"])
            .with_remove()
            .with_optionals("--network", self.service.network, "--entrypoint", "ssh-keyscan")
            .with_command("-p", str(self.port), "borg-server")
            .execute(capture_output=True, text=True)
            .stdout
        )

    def leave_lock(self, lock, roster, holder):
        """Leave an exclusive lock with this roster and holder, as a borg serve that died does."""
        command = f"mkdir {lock}.exclusive && touch {lock}.exclusive/{holder} && echo '{roster}' > {lock}.roster"
        docker.exec_(self.service.name).with_command("sh", "-c", command).execute()

    def segments(self, path):
        """Return the data segments of the repository at path."""
        return set(docker.exec_(self.service.name).with_command("find", f"{path}/data", "-type", "f").execute().split())


@define
class BorgExporter:
    """Borg exporter service, scraped as Prometheus does."""

    service: DockerContainer

    @property
    def url(self):
        """URL of the metrics on the compose network, where the exporter's port isn't published."""
        return f"http://{self.service.ip}:9996/metrics"

    def value(self, name, **labels):
        """Return the value of the sample with name and exactly these labels, or None."""
        with urlopen(self.url) as response:  # noqa: S310
            families = text_string_to_metric_families(response.read().decode())
            samples = [sample for family in families for sample in family.samples]
        return next((sample.value for sample in samples if sample.name == name and sample.labels == labels), None)


@pytest.fixture(scope="session")
def borg_server(borg_server_service, source_ssh):
    """Borg server fixture, reached with the source's SSH key."""
    return BorgServer(borg_server_service, source_ssh)


@pytest.fixture(scope="session")
def borg_exporter(borg_exporter_service):
    """Borg exporter fixture."""
    return BorgExporter(borg_exporter_service)
