"""Prometheus fixtures."""

import json
from time import monotonic, sleep
from urllib.request import urlopen

import pytest
from attrs import define
from pytest_xdocker.docker import DockerContainer


@define
class Prometheus:
    """Prometheus service, queried through its HTTP API."""

    service: DockerContainer

    @property
    def url(self):
        """URL of the API on the compose network, where Prometheus's port isn't published."""
        return f"http://{self.service.ip}:9090/api/v1"

    def targets(self, job):
        """Return the active targets of job."""
        with urlopen(f"{self.url}/targets?state=active") as response:  # noqa: S310
            targets = json.load(response)["data"]["activeTargets"]
        return [target for target in targets if target["labels"]["job"] == job]

    def health(self, job, timeout=30):
        """Return the health of job's targets, up or down, waiting up to timeout seconds for their first scrape."""
        deadline = monotonic() + timeout
        while (health := {target["health"] for target in self.targets(job)}) <= {"unknown"} and monotonic() < deadline:
            sleep(1)
        return health


@pytest.fixture(scope="session")
def prometheus(prometheus_service):
    """Prometheus fixture."""
    return Prometheus(prometheus_service)
