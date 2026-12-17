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

    def segments(self, path):
        """Return the data segments of the repository at path."""
        return set(docker.exec_(self.service.name).with_command("find", f"{path}/data", "-type", "f").execute().split())


@pytest.fixture(scope="session")
def borg_server(borg_server_service, source_ssh):
    """Borg server fixture, reached with the source's SSH key."""
    return BorgServer(borg_server_service, source_ssh)
