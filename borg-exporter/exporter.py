"""Prometheus exporter for the repositories that borg-server receives, without opening them."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPOSITORIES = Path("/repositories")
EXPECTED_BACKUPS = Path("/expected_backups")
PORT = 9996


def label(value):
    """Escape a label value, since sources choose their repositories' names."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def metrics(root, expected):
    """Return the metrics of each repository under root, as <source>/<project>, and of each line of expected."""
    timestamps, sizes = [], []
    for transactions in sorted(root.glob("*/*/transactions")):
        repository = transactions.parent
        labels = f'source="{label(repository.parent.name)}",project="{label(repository.name)}"'
        try:
            # Append-only repositories log every commit in transactions; reading them doesn't.
            timestamp = transactions.stat().st_mtime
            size = sum(path.stat().st_size for path in (repository / "data").rglob("*") if path.is_file())
        except OSError:
            continue
        timestamps.append(f"borg_last_backup_timestamp{{{labels}}} {timestamp}")
        sizes.append(f"borg_repository_size_bytes{{{labels}}} {size}")
    backups = []
    for line in expected.read_text().splitlines():
        if line.strip():
            source, _, project = line.strip().partition("/")
            backups.append(f'borg_expected_backup{{source="{label(source)}",project="{label(project)}"}} 1')
    return "\n".join([
        "# HELP borg_last_backup_timestamp Time of the repository's last commit, in seconds since the epoch.",
        "# TYPE borg_last_backup_timestamp gauge",
        *timestamps,
        "# HELP borg_repository_size_bytes Size of the repository's data, in bytes.",
        "# TYPE borg_repository_size_bytes gauge",
        *sizes,
        "# HELP borg_expected_backup A repository this host expects, from config/<target>/backups.",
        "# TYPE borg_expected_backup gauge",
        *backups,
        "",
    ])


class Handler(BaseHTTPRequestHandler):
    """Serve the metrics at /metrics."""

    def do_GET(self):
        if self.path != "/metrics":
            self.send_error(404)
            return
        body = metrics(REPOSITORIES, EXPECTED_BACKUPS).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        """Don't log every scrape."""


if __name__ == "__main__":
    server = ThreadingHTTPServer(("", PORT), Handler)
    print(f"Listening on port {PORT}", flush=True)
    server.serve_forever()
