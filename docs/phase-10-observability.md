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

Migration 007 follows 006. PostgreSQL rejects UPDATE, DELETE and TRUNCATE using a
statement trigger. Actor/resource identifiers have no foreign keys, preserving
history after resource or account deletion. This is application/database guardrail
immutability, not cryptographic or external tamper evidence: a table owner or
privileged operator can disable the trigger, alter/drop the table, or downgrade
the migration. Use restricted runtime database roles and external archival for
stronger retention. Existing repositories commit mutations separately from audit
inserts: process/DB failure between commits can leave a mutation without an event;
an audit write failure surfaces as an error and is not silently discarded.

Verification uses `backend/tests/test_phase10.py` with disposable PostgreSQL and
Redis. `PHASE10_TEST_DATABASE=1` explicitly opts into migrations/downgrades in the
configured disposable database. Never use this flag against production.


## Verification recorded for this change

The focused Phase 10 suite plus existing Phase 9 regressions passed together:
19 tests with both PostgreSQL opt-in flags enabled. PostgreSQL 16 and Redis 7
ran in disposable containers on a separate Docker network. Migration upgrade to
007, downgrade to 006 and re-upgrade passed. The HTTP → Redis → conductor test
uses real queue/reply operations and the real API/service code with a stub node
handler, and verifies deploy replay and run/halt/stop/delete audit history.
Real-handler failure logging and command-loop reconciliation recovery have
separate focused regressions. No production nodes or broker orders were used.

An independent read-only Codex 6.1 Sol high review identified cancellation audit
omission, missing handler exception diagnostics, reconciliation retry state, and
partial cookie redaction. All were addressed with regressions. Tracking:
GitHub issues #11 (secret-safe logging), #12 (cancellation audit), #13 (handler
diagnostics), and #14 (reconciliation recovery). Issue #15 covers ambiguous enqueue delivery.
The existing IBKR safety test also passed in its trading test image; actual app
401/404/500 request-header smoke checks passed with JSON logging.
