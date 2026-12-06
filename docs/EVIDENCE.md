# Verification evidence

## Published release (historical)

The published [v1.0.0 release](https://github.com/bconnell/TriageDock/releases/tag/v1.0.0)
targets commit `fa44265034b4b1113f4dde1e75d7d727e7e2f15d`.
GitHub reports completed `backend`, `frontend`, `docker`, and `security`
checks with successful conclusions for that exact commit on 20 October 2026.
Those results are **not evidence for any newer commit**.

## Current source after v1.0.0

The post-release source contains implementations and regression test cases for:

- Reader/operator authorization and login abuse limits, including legitimate
  repeated login and shared-address failure accounting.
- Source-scoped ingest credentials, bounded history, and PostgreSQL
  simultaneous-ingest probes.
- Outbox claim recovery, a two-delivery dispatch budget, event-time payload
  snapshots, optional HMAC-signed webhooks, refusal to follow redirects,
  and simultaneous delivery-claim probes.
- Accessible incident details, race-safe detail selection, session expiry
  handling, and a keyboard-accessible sign-out control down to a 320px viewport.
- Guarded 64 KiB alert bodies, real-session CSRF negative tests, backup
  staging and checksum comparison, isolated restore startup, and resource
  preflight scripts.

**Execution status for post-release source:** Backend tests, migration checks,
frontend type checking/build/tests, browser acceptance, PostgreSQL concurrency,
local dependency audits, live webhook receiver, and backup/restore exercises
have **not** been executed successfully against the post-release code in this
session. No stable release or production-readiness claim is authorized.

An isolated Python 3.13 check of `urllib.request.Request` HMAC header handling
succeeded in this session. It tested Python's header behavior alone, **not** the
Django integration, actual delivery worker, or production deployment.

## Required exact-commit acceptance

Run and record the exact source revision, test environment, exit code, and
relevant results for each gate before writing public completion claims:

1. Review the complete Git diff and `python scripts/check_public_copy.py`.
2. Run `scripts/verify-local.ps1` with repository-local dependencies.
3. Run `scripts/verify-compose.ps1 -ConfirmIsolatedRun` against an isolated
   PostgreSQL/Redis test project when resource gates permit.
4. Exercise the actual UI at desktop, tablet, and mobile widths with keyboard
   navigation, authorization checks, and incident transitions.
5. Test outbound delivery, signature verification, retries, replay rejection,
   worker restarts, and the failure/duplicate cases with an isolated receiver.
6. Create an authorized local database backup and verify restoration into a
   new isolated database. Inspect record counts; do not touch the live volume.
7. Run a fresh dependency, secret, legal/privacy/IP applicability and
   documentation claim review for the exact candidate.
8. Publish a later release only after each relevant executable gate has
   recorded evidence and the reviewed commit matches the tag.

**Safety:** No test may overwrite personal files, unrelated repositories,
real alerts, existing database volumes or user backups. Stop when RAM,
commit or disk budgets cannot be measured or are insufficient. Tests must not
modify OS settings or bypass security controls. All destructive cleanup
requires specific authorization.

A failed or unavailable check remains marked **not verified**. Merging a source
change cannot substitute for a test result.

## Configuration integration acceptance

The shared Compose environment must pass webhook allowlist, cookie, redirect, HSTS and proxy settings to migrate, web, worker and beat. `python scripts/verify_compose_config.py` renders the actual Compose model with the committed example env file and synthetic process overrides, checks every consumer and confirms loopback-only web publication and no database/Redis port publication. It does not start containers, create temporary files, read the user's .env or establish successful runtime behavior. The source gate also checks the shared mappings. Run these checks and the full current-candidate gates before integration.

For configured outbound HTTPS receivers, the administrator's host allowlist and redirect refusal are not a complete network egress boundary: DNS can resolve a permitted hostname to private addresses or change between resolutions. Use a separately enforced outbound network policy in deployments that need to exclude private or reserved destinations. Do not enable notifications with an untrusted destination or claim DNS-rebinding resistance without independent egress proof. HMAC-SHA-256 signing is optional; preserve the existing receiver contract and plan versioned signature migration if a new algorithm becomes necessary. Verify signature, rotation, replay handling and real receiver behavior separately.

## Critical development-toolchain advisory remediation

The vendor-published Vite advisory GHSA-p4f5-76q4-ffq7 (CVE-2026-140097) affects the previous Vite 7.1.12 when the development server is exposed to the network. The Vitest UI server advisory GHSA-5xrq-8626-4rwp affects the previous Vitest 3.2.4 in its documented configurations. The candidate pins Vite 7.3.8, Vitest 4.1.12 and the compatible esbuild 0.28.2 family. Vitest is upgraded within its supported Node/Vite ranges; the existing configuration uses Node unit tests, not the browser/UI server. Keep dev servers bound to loopback.

The narrow candidate lock was assembled from the npm-resolved, CI-tested package metadata in the independently verified Rapid Robot lock blob 4a37a8a6cc5f066d39057317edff06c9f8de15f7; only the affected development toolchain and required transitive packages changed. Static graph traversal checked all required nodes and 76 incoming/changed version constraints; unused old Vitest nodes were removed. This is NOT a TriageDock npm resolver execution or successful npm ci. The exact TriageDock lock must pass npm ci, type checking, tests, production build and the full dependency audit before merge. The manual CI and local security checks now include development dependencies; a vendor advisory may precede registry audit data. Do not claim a clean audit or widen dev-server exposure.

## Delivery and backup acceptance implementation

Manual CI now explicitly runs `incidents.tests.live_delivery_proof` with the Django test database and an ephemeral, loopback-only TLS receiver. It verifies certificate rejection, certificate-validated HTTPS, HMAC coverage, event identity, redirect refusal, failure/retry, success and absence of repeated sends after completion. The fixture uses a test certificate without weakening the production destination validator or modifying system trust. This exercises the real HTTP delivery function, not a separate restarted Celery process. Worker restart and receiver-side durable deduplication remain separate acceptance checks.

The manual Docker job uses a unique CI-only Compose project and adds a synthetic archive/restore proof that creates a separate PostgreSQL database, performs transactional restore and compares hashes of ordered complete rows in the four application tables. It cannot run against a normal local project. The Windows operator restore command rejects reparse points, checks resources and copied archive hash, restores atomically, and checks all four tables. The actual owner backup comparison remains necessary; a readable archive and counts alone do not certify source completeness. No executable result is claimed until the exact candidate is run; manual-only CI remains unchanged.
