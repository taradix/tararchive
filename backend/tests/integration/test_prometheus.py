"""Integration tests for the prometheus service."""


def test_prometheus_scrapes_the_exporter(prometheus):
    """Prometheus should scrape the exporter, for another Prometheus to federate."""
    assert prometheus.health("borg") == {"up"}
