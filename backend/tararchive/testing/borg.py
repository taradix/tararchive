"""Borg server fixtures."""

from pathlib import Path

import pytest
from attrs import define
from pytest_xdocker.docker import DockerContainer, docker

SSH = "ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -p 2222"


@define
class BorgServer:
    """Borg server service, reached with a source's SSH key."""

    service: DockerContainer
    ssh: Path

    def url(self, path):
        """Return the URL of the repository at path."""
        return f"ssh://root@borg-server:2222{path}"

    def source(self, command):
        """Run a shell command in a source container, with the source's SSH key."""
        return (
            docker.run(self.service.inspect["Config"]["Image"])
            .with_remove()
            .with_optionals("--network", self.service.network, "--entrypoint", "sh")
            .with_volume(self.ssh, "/root/.ssh")
            .with_env("BORG_PASSPHRASE", "test")
            .with_env("BORG_RSH", SSH)
            .with_command("-c", command)
            .execute(capture_output=True, text=True, check=False)
        )

    def segments(self, path):
        """Count the data segments of the repository at path."""
        return len(docker.exec_(self.service.name).with_command("ls", f"{path}/data/0").execute().split())


@pytest.fixture(scope="session")
def borg_server(borg_server_service, source_ssh):
    """Borg server fixture, reached with the source's SSH key."""
    return BorgServer(borg_server_service, source_ssh)
