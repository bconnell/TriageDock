"""Check real Compose interpolation with synthetic values; never start services."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = {
    "NOTIFICATION_WEBHOOK_URL": "https://alerts.example.test/events",
    "NOTIFICATION_WEBHOOK_ALLOWED_HOSTS": "alerts.example.test",
    "NOTIFICATION_WEBHOOK_SECRET": "synthetic-signing-key-for-config-only-2026",
    "SECURE_COOKIES": "1",
    "SECURE_SSL_REDIRECT": "1",
    "SECURE_HSTS_SECONDS": "300",
    "SECURE_HSTS_SUBDOMAINS": "1",
    "TRUST_PROXY_SSL_HEADER": "1",
}
FIXTURE = {
    "DJANGO_SECRET_KEY": "synthetic-django-key-for-config-only-2026",
    "INGEST_API_KEY": "synthetic-ingestion-key-for-config-only-2026",
    "POSTGRES_PASSWORD": "synthetic-db-password-only-2026",
    "DJANGO_DEBUG": "0",
    "DJANGO_ALLOWED_HOSTS": "localhost,127.0.0.1",
    "DJANGO_CSRF_TRUSTED_ORIGINS": "http://localhost:8000",
    "POSTGRES_DB": "triagedock",
    "POSTGRES_USER": "triagedock",
    "INGEST_SHARED_KEY_ENABLED": "1",
    **EXPECTED,
}


def main():
    # Host environment takes precedence over an env file. Exclude project and
    # Compose overrides so real credentials/settings cannot affect this check.
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() not in FIXTURE
                   and not key.upper().startswith("COMPOSE_")}
    with tempfile.TemporaryDirectory(prefix="triagedock-config-") as directory:
        path = Path(directory) / "synthetic.env"
        path.write_text("".join(f"{k}={v}\n" for k, v in FIXTURE.items()),
                        encoding="utf-8")
        result = subprocess.run(
            ["docker", "compose", "--env-file", str(path), "-f",
             str(ROOT / "compose.yaml"), "-p", "td-config-proof",
             "config", "--format", "json"],
            cwd=ROOT, env=environment, capture_output=True, text=True,
            timeout=30, check=False,
        )
    if result.returncode:
        raise RuntimeError("Compose configuration rendering failed; no service was started")
    services = json.loads(result.stdout)["services"]
    for service in ("migrate", "web", "worker", "beat"):
        for key, expected in EXPECTED.items():
            actual = services[service]["environment"].get(key)
            if str(actual) != expected:
                raise AssertionError(f"{service} did not receive {key}")
    if services["db"].get("ports") or services["redis"].get("ports"):
        raise AssertionError("Database or Redis unexpectedly publishes a port")
    ports = services["web"].get("ports", [])
    if len(ports) != 1 or ports[0].get("host_ip") != "127.0.0.1":
        raise AssertionError("Web must publish only on IPv4 loopback")
    print("PASS: rendered Compose configuration for all four application services")


if __name__ == "__main__":
    main()
