"""Explicit real TLS receiver gate; run with Django's isolated test database.

No external endpoint or production configuration changes. The fixture overrides
only test settings and trusts only a freshly generated test certificate via the
child process environment. It does not disable certificate verification.
"""
import hashlib
import hmac
import json
import os
import shutil
import ssl
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from incidents.models import NotificationDelivery
from incidents.services import ingest_alert
from incidents.tasks import process_due_deliveries, send_delivery


SECRET = "synthetic-local-receiver-signing-key-2026"
ALERT = {
    "source": "tls-proof", "external_key": "synthetic",
    "title": "Synthetic incident", "severity": "high",
}


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 65536:
            self.send_error(400)
            return
        body = self.rfile.read(length)
        stamp = self.headers.get("X-TriageDock-Timestamp", "")
        signature = self.headers.get("X-TriageDock-Signature", "")
        expected = "sha256=" + hmac.new(
            SECRET.encode(), stamp.encode() + b"." + body, hashlib.sha256
        ).hexdigest()
        valid = stamp.isdecimal() and abs(int(stamp) - int(time.time())) <= 120
        valid = valid and hmac.compare_digest(signature, expected)
        self.server.received.append((self.path, json.loads(body), valid))
        code = self.server.responses.pop(0) if self.server.responses else 204
        self.send_response(code if valid else 403)
        if code == 302 and valid:
            self.send_header("Location", "/unexpected")
        self.send_header("Content-Length", "0")
        self.end_headers()


class BoundedServer(HTTPServer):
    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(3)
        return sock, address


class LiveDeliveryProof(TransactionTestCase):
    def setUp(self):
        openssl = shutil.which("openssl")
        self.assertIsNotNone(openssl, "OpenSSL required for explicit live TLS proof")
        root = Path(__file__).resolve().parents[3]
        temp = tempfile.TemporaryDirectory(prefix="td-live-tls-", dir=root)
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        cert = directory / "fixture.crt"
        key = directory / "fixture.key"
        subprocess.run(
            [openssl, "req", "-x509", "-newkey", "rsa:2048", "-sha256",
             "-nodes", "-days", "1", "-subj", "/CN=127.0.0.1",
             "-addext", "subjectAltName=IP:127.0.0.1",
             "-keyout", str(key), "-out", str(cert)],
            check=True, capture_output=True, timeout=30,
        )
        self.server = BoundedServer(("127.0.0.1", 0), Receiver)
        self.addCleanup(self.server.server_close)
        self.server.received = []
        self.server.responses = []
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True,
                                                 do_handshake_on_connect=False)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()

        def stop():
            self.server.shutdown()
            thread.join(timeout=5)
            self.assertFalse(thread.is_alive(), "Fixture receiver did not stop")
        self.addCleanup(stop)
        self.cert = str(cert)
        self.url = f"https://127.0.0.1:{self.server.server_port}/events"

    def make_due(self, delivery):
        NotificationDelivery.objects.filter(pk=delivery.pk).update(
            next_attempt_at=timezone.now()
        )

    def test_real_tls_signature_trust_and_no_repeat(self):
        with override_settings(NOTIFICATION_WEBHOOK_URL=self.url,
                               NOTIFICATION_WEBHOOK_SECRET=SECRET):
            incident, _ = ingest_alert(ALERT)
            delivery = NotificationDelivery.objects.get(event__incident=incident)
            # An ephemeral self-signed certificate is not part of the normal trust store.
            self.assertFalse(send_delivery(delivery.pk))
            self.assertEqual(self.server.received, [])
            self.make_due(delivery)
            with patch.dict(os.environ, {"SSL_CERT_FILE": self.cert}):
                self.assertTrue(send_delivery(delivery.pk))
                self.assertEqual(process_due_deliveries(), 0)
            delivery.refresh_from_db()
            self.assertEqual(delivery.status, "sent")
            self.assertEqual(delivery.attempts, 2)
            self.assertEqual(len(self.server.received), 1)
            path, payload, valid = self.server.received[0]
            self.assertEqual(path, "/events")
            self.assertTrue(valid)
            self.assertEqual(payload["event_id"], delivery.event_id)
            self.assertEqual(payload["title"], ALERT["title"])

    def test_real_tls_redirect_refusal_retry_and_recovery(self):
        self.server.responses = [302, 503, 204]
        with override_settings(NOTIFICATION_WEBHOOK_URL=self.url,
                               NOTIFICATION_WEBHOOK_SECRET=SECRET), \
                patch.dict(os.environ, {"SSL_CERT_FILE": self.cert}):
            incident, _ = ingest_alert(ALERT)
            delivery = NotificationDelivery.objects.get(event__incident=incident)
            self.assertFalse(send_delivery(delivery.pk))
            self.make_due(delivery)
            self.assertFalse(send_delivery(delivery.pk))
            self.make_due(delivery)
            self.assertTrue(send_delivery(delivery.pk))
            self.assertEqual(process_due_deliveries(), 0)
            delivery.refresh_from_db()
            self.assertEqual(delivery.status, "sent")
            self.assertEqual(delivery.attempts, 3)
            self.assertEqual([item[0] for item in self.server.received], ["/events"] * 3)
            self.assertTrue(all(item[2] for item in self.server.received))
            self.assertEqual({item[1]["event_id"] for item in self.server.received},
                             {delivery.event_id})
