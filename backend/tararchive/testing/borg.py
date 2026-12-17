"""Borg server fixtures."""

from pathlib import Path

import pytest
from attrs import define
from pytest_xdocker.docker import DockerContainer, docker


@define
class BorgServer:
    """Borg server service, reached with a source's SSH key."""

    service: DockerContainer
    ssh: Path
    port: int

    @classmethod
    def from_service(cls, service: DockerContainer, ssh: Path) -> "BorgServer":
        return cls(service, ssh, service.exposed_port)

    @property
    def rsh(self):
        """SSH command to the borg-server, trusting any host key."""
        return f"ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -p {self.port}"

    def url(self, path):
        """Return the URL of the repository at path."""
        return f"ssh://root@borg-server:{self.port}{path}"

    def source(self, command):
        """Run a shell command in a source container, with the source's SSH key."""
        return (
            docker.run(self.service.inspect["Config"]["Image"])
            .with_remove()
            .with_optionals("--network", self.service.network, "--entrypoint", "sh")
            .with_volume(self.ssh, "/root/.ssh")
            .with_env("BORG_PASSPHRASE", "test")
            .with_env("BORG_RSH", self.rsh)
            .with_command("-c", command)
            .execute(capture_output=True, text=True, check=False)
        )

    def segments(self, path):
        """Count the data segments of the repository at path."""
        return len(docker.exec_(self.service.name).with_command("ls", f"{path}/data/0").execute().split())


@pytest.fixture(scope="session")
def borg_server(borg_server_service, source_ssh):
    """Borg server fixture, reached with the source's SSH key."""
    return BorgServer.from_service(borg_server_service, source_ssh)
