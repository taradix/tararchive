"""Integration tests for the prometheus service."""

import json
from time import monotonic, sleep
from urllib.request import urlopen


def scrape_health(service):
    """Return the health of the borg job's targets: none until discovered, unknown until scraped, then up or down."""
    with urlopen(f"http://{service.ip}:9090/api/v1/targets?state=active") as response:
        targets = json.load(response)["data"]["activeTargets"]
    return {target["health"] for target in targets if target["labels"]["job"] == "borg"}


def test_prometheus_scrapes_the_exporter(prometheus_service):
    """Prometheus should scrape the exporter, for taramonit to federate."""
    deadline = monotonic() + 30
    while (health := scrape_health(prometheus_service)) <= {"unknown"} and monotonic() < deadline:
        sleep(1)

    assert health == {"up"}
