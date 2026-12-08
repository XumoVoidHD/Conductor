# Observability and audit history

Set `LOG_FORMAT=json` (or `text`, the default) and `LOG_LEVEL=INFO` on the
backend and conductor. JSON records contain timestamp, level, logger, request_id,
user_id, node_id and message. Exception records include type and stack locations;
exception values, source lines and local variables are omitted. SQL parameter
logging is disabled even with DEBUG. Never log command payloads, bootstrap JSON,
credentials, tokens, cookies or authorization headers. Redaction covers common
labelled credentials, auth schemes, JWTs and credential-bearing URLs; arbitrary
unlabelled secrets cannot be detected, so safe logging call sites remain essential.

HTTP accepts a single `X-Request-ID` containing 1–128 ASCII letters, digits or
`._:-`, starting with a letter or digit. Missing, duplicate or invalid IDs become
UUID4s. All responses, including validation, auth and server errors, echo the ID.
The outer ASGI wrapper resets context on completion or exception; thread workers
inherit context. Redis commands carry the request_id alongside a separate
correlation_id for reply routing. Conductor command handling scopes and resets
request, actor and node context. Request IDs are correlation labels, never an
identity or authorization mechanism.

`GET /api/v1/audit?limit=50&offset=0` returns items, total, limit and offset.
Limit is 1–200. Authenticated users see their actor UUID only; ADMIN sees all,
including failed logins with no matching account (user_id=null). Results sort by
created_at ascending then event UUID ascending, giving stable ordering on ties.
Offset pagination can shift under concurrent inserts; it is not a snapshot cursor.
The endpoint exposes no update/delete operations.

Events cover auth.login, strategy.register, strategy.grant_access, node.deploy,
node.run, node.halt, node.stop and node.delete across REST and legacy dashboard
service callers. Resource identifiers are strategy slugs or node IDs. Outcomes
are success for confirmed completion, failure for rejection/confirmed error, or
dispatched when command submission began but delivery or completion cannot be
confirmed (including an enqueue timeout/cancellation).
A dispatched result is not proof of execution. Cancellation after dispatch also records a dispatched event before propagating cancellation.
Repeated grants that already exist produce no new success event. Cached deploy replays bypass the
operation and its audit hook, preventing duplicate successes. Login failures
for known accounts use that account UUID; unknown accounts use null. Payloads,
passwords and exception messages are never stored in audit records.

Migration `007_audit_events` follows `006_broker_profiles_and_modes` (and sits alongside later migrations `008_strategy_presets` through `011_trading_node_last_snapshot` at `head`). PostgreSQL rejects `UPDATE`, `DELETE`, and `TRUNCATE` on `audit_events` using a statement trigger (`audit_events_append_only`). Actor/resource identifiers have no foreign keys, preserving history after resource or account deletion. This is application/database guardrail immutability, not cryptographic or external tamper evidence: a table owner or privileged operator can disable the trigger, alter/drop the table, or downgrade the migration. Use restricted runtime database roles and external archival for stronger retention. Existing repositories commit mutations separately from audit inserts: process/DB failure between commits can leave a mutation without an event; an audit write failure surfaces as an error and is not silently discarded.

Verification uses `backend/tests/test_phase10.py` with disposable PostgreSQL and Redis. `PHASE10_TEST_DATABASE=1` explicitly opts into `alembic upgrade head` and a `006_broker_profiles_and_modes` → `head` migration round-trip in the configured disposable database. Never use this flag against production.

## Scope & design notes

- Real-queue HTTP → Redis → conductor tests in `backend/tests/test_phase10.py` use a stub node handler to verify `X-Request-ID` propagation, deploy idempotency replay, and `node.run`/`node.halt`/`node.stop`/`node.delete` audit history without spawning live containers or broker orders.
- Dedicated regressions cover ambiguous enqueue (`dispatched`) recording, cancellation audit preservation, real-handler failure stack-frame logging, command-loop reconciliation recovery, `Cookie` / `Set-Cookie` / `uvicorn.access` redaction, and `audit_events` trigger enforcement.
- See [Tests & CI](phase-11-testing.md) for the full test runner commands and CI setup.
