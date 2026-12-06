#!/usr/bin/env bash
set -euo pipefail

# CI-only proof; never point this at a user database or backup.
: "${GITHUB_RUN_ID:?isolated GitHub run required}"
: "${GITHUB_RUN_ATTEMPT:?isolated GitHub attempt required}"
expected="td-ci-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
if [[ "${GITHUB_ACTIONS:-}" != true || "${COMPOSE_PROJECT_NAME:-}" != "$expected" ||
      ! "$GITHUB_RUN_ID" =~ ^[0-9]+$ || ! "$GITHUB_RUN_ATTEMPT" =~ ^[0-9]+$ ]]; then
  echo "Refusing restore outside the explicitly isolated CI Compose project" >&2
  exit 2
fi
restore="td_restore_${GITHUB_RUN_ID}_${GITHUB_RUN_ATTEMPT}"
archive="/tmp/td-proof-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.dump"
db() { docker compose -p "$expected" exec -T db "$@"; }
# Smoke created exactly one fixture and two events. Add only synthetic outbox
# and revoked credential fixtures to demonstrate these tables survive restore.
docker compose -p "$expected" exec -T web python manage.py shell -c '
from django.utils import timezone
from incidents.models import Incident, IncidentEvent, NotificationDelivery, IngestCredential
i = Incident.objects.get(source="ci", external_key="idempotent")
assert Incident.objects.count() == 1 and i.occurrences == 2
e = IncidentEvent.objects.get(incident=i, kind="created")
NotificationDelivery.objects.create(event=e, payload={"event_id": e.pk, "title": "Synthetic CI restore"})
IngestCredential.objects.create(label="ci-restore-revoked", source="ci", key_digest="a"*64, revoked_at=timezone.now())
assert IncidentEvent.objects.count() == 2
assert NotificationDelivery.objects.count() == 1
assert IngestCredential.objects.count() == 1
'
db sh -c 'test ! -e "$1" && pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f "$1"' sh "$archive"
db pg_restore --list "$archive" >/dev/null
db sh -c 'createdb -U "$POSTGRES_USER" "$1"' sh "$restore"
db sh -c 'pg_restore --single-transaction --exit-on-error --no-owner --no-acl -U "$POSTGRES_USER" -d "$1" "$2"' sh "$restore" "$archive"
for table in incidents_incident incidents_incidentevent incidents_notificationdelivery incidents_ingestcredential; do
  query="SELECT row_to_json(t)::text FROM $table AS t ORDER BY id"
  source_hash=$(db sh -c 'psql -XAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"' sh "$query" | sha256sum)
  restore_hash=$(db sh -c 'psql -XAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1" -c "$2"' sh "$restore" "$query" | sha256sum)
  test "$source_hash" = "$restore_hash"
  echo "Restored exact synthetic rows: $table"
done
# Both databases remain inside this ephemeral CI project. No user volume or
# backup is removed. Existing Compose cleanup stops only the project.
echo "PASS: isolated synthetic database archive and content restoration"
