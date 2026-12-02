# Phase 2: Per-Correlation Redis Request/Reply

## What is happening in this phase
Replace the shared `conductor:events` list and `LRANGE` polling loop with per-command reply keys (`conductor:reply:<correlation_id>`) using Redis `BRPOP` and a short TTL.

---

## Why
Currently:
- [conductor_node/redis_bus.py](../conductor_node/redis_bus.py) publishes every response with `LPUSH conductor:events ...` and **never trims or expires** the list, causing Redis memory to grow forever.
- [backend/app/services/conductor_client.py](../backend/app/services/conductor_client.py) waits for a reply by polling `LRANGE conductor:events 0 29` every `0.25s`.
- Under concurrent API traffic (or bursts >30 commands), an event can fall past index `29` before the caller reads it, causing false `504 Gateway Timeout` errors even when `conductor` succeeded — and polling every `0.25s` wastes CPU and adds up to 250 ms of artificial latency per command.

---

## Rough idea of how
1. **Conductor side (`RedisBus.publish_event`):**
   - Push the serialized event JSON onto a dedicated reply key `conductor:reply:{event.correlation_id}` with `LPUSH` and set an expiry (e.g., `EXPIRE 60` seconds) in a Redis pipeline/transaction so orphaned replies clean themselves up automatically.
   - Optionally keep a capped audit list/stream (`LTRIM conductor:events 0 199`) if recent-event inspection is still wanted.
2. **Backend side (`ConductorClient.wait_for_event`):**
   - Instead of a `while` loop calling `lrange(..., 0, 29)` + `time.sleep(0.25)`, block directly with `BRPOP(f"conductor:reply:{correlation_id}", timeout=timeout_sec)`.
   - Delete the key (or let the 60 s TTL expire it) and parse the single JSON payload returned.

---

## How to verify
- Run 50 concurrent `status` / `list` commands against `ConductorClient` and confirm every request receives its exact matching `correlation_id` reply with zero timeouts.
- Inspect Redis keys (`redis-cli LLEN conductor:events` / `KEYS conductor:reply:*`) after 60 seconds to confirm zero unbounded list growth.
