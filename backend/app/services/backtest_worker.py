"""Durable queue consumer; each backtest runs in its own broker-free container."""
from __future__ import annotations

import json
import logging
import os
import shutil
import socket
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import docker
from docker.errors import ImageNotFound, NotFound
from sqlalchemy import delete, select, text, update

from app.core.database import SessionLocal, engine
from app.db.models.backtest_job import BacktestJob
from app.db.models.backtest_report import BacktestReport
from app.db.models.strategy import DB_STRATEGY_SOURCE_URL, Strategy
from app.services.strategy_validator import validate_strategy_source

logger = logging.getLogger(__name__)
RESULT_PREFIX = "CONDUCTOR_BACKTEST_RESULT="
LOCK_ID = 804025001  # One consumer; crash recovery can safely retire interrupted runs.
MAX_RESULT_BYTES = 25 * 1024 * 1024


def claim_job() -> tuple[str, dict[str, Any]] | None:
    with SessionLocal() as db:
        job = db.scalar(select(BacktestJob).where(BacktestJob.status == "queued")
                        .order_by(BacktestJob.created_at).with_for_update(skip_locked=True).limit(1))
        if job is None:
            return None
        strategy = db.get(Strategy, job.strategy_id) if job.strategy_id else None
        source_code = job.strategy_source_code or (strategy.source_code if strategy else None)
        payload = {
            "symbol": job.symbol, "timeframe": job.timeframe,
            "start_date": job.start_date.isoformat(), "end_date": job.end_date.isoformat(),
            "initial_balance": job.initial_balance, "config": dict(job.config or {}),
            "strategy": {
                "slug": strategy.slug if strategy else job.strategy_slug,
                "module": strategy.module, "class_name": strategy.class_name,
                "config_class": strategy.config_class, "source_url": strategy.source_url,
                "source_code": source_code,
            } if strategy else None,
        }
        db.execute(delete(BacktestReport).where(BacktestReport.job_id == job.id))
        job.status = "running"
        job.error_message = None
        job.result_summary = None
        job.completed_at = None
        job_id = str(job.id)
        db.commit()
        return job_id, payload


def finish_job(job_id: str, result: dict[str, Any]) -> None:
    job_uuid = uuid.UUID(job_id)
    with SessionLocal() as db:
        updated = db.execute(update(BacktestJob).where(
            BacktestJob.id == job_uuid, BacktestJob.status == "running",
        ).values(
            status=result["status"], result_summary=result.get("result_summary"),
            error_message=result.get("error_message"), completed_at=datetime.now(timezone.utc),
        ))
        if updated.rowcount and result.get("status") == "completed" and isinstance(result.get("report"), dict):
            report = result["report"]
            db.execute(delete(BacktestReport).where(BacktestReport.job_id == job_uuid))
            db.add(
                BacktestReport(
                    job_id=job_uuid,
                    quantstats_html=report.get("quantstats_html"),
                    metrics=report.get("metrics") or {},
                    equity_curve=report.get("equity_curve") or [],
                    trades=report.get("trades") or [],
                    fills=report.get("fills") or [],
                    report_error=report.get("report_error"),
                )
            )
        db.commit()


def _cleanup_dir(path: Path) -> None:
    if not path.exists():
        return
    for root, dirs, files in os.walk(path, topdown=True):
        try:
            os.chmod(root, 0o700)
        except OSError:
            pass
        for name in files:
            try:
                os.chmod(Path(root) / name, 0o600)
            except OSError:
                pass
    shutil.rmtree(path, ignore_errors=True)


def execute_job(
    client: Any,
    job_id: str,
    payload: dict[str, Any],
    catalog_source: str,
    *,
    output_dir: str | None = None,
    output_volume: str | None = None,
) -> dict[str, Any]:
    if not payload["strategy"]:
        return {"status": "failed", "error_message": "The strategy for this backtest no longer exists."}
    strategy_spec = dict(payload["strategy"])
    source_url = strategy_spec.get("source_url")
    if source_url not in {"local://strategies", DB_STRATEGY_SOURCE_URL}:
        return {"status": "failed", "error_message": "Backtests currently support local://strategies or db://strategies only."}
    container = None
    job_dir: Path | None = None
    try:
        run_payload = dict(payload)
        source_code = strategy_spec.pop("source_code", None)
        run_payload["strategy"] = strategy_spec

        volumes = {catalog_source: {"bind": "/catalog", "mode": "ro"}}
        if output_dir and output_volume:
            base_dir = Path(output_dir)
            base_dir.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(base_dir, 0o755)
            except OSError:
                pass
            job_dir = base_dir / job_id
            job_dir.mkdir(parents=True, exist_ok=True)
            job_mode = 0o700
            try:
                os.chown(job_dir, 65534, 65534)
            except OSError:
                job_mode = 0o777
            try:
                os.chmod(job_dir, job_mode)
            except OSError:
                pass
            volumes[output_volume] = {"bind": "/backtest-runs", "mode": "rw"}

        if source_url == DB_STRATEGY_SOURCE_URL:
            slug = str(strategy_spec.get("slug") or "").strip()
            if not slug:
                module_name = str(strategy_spec.get("module") or "")
                slug = module_name.split(".", 1)[1] if module_name.startswith("strategies.") else ""
            if not slug or not slug.isidentifier():
                return {"status": "failed", "error_message": "Invalid database strategy identifier."}
            if not isinstance(source_code, str) or not source_code.strip():
                return {"status": "failed", "error_message": "Database strategy is missing source code."}
            validation = validate_strategy_source(source_code, slug)
            if not validation.valid:
                msg = validation.errors[0].message if validation.errors else "Invalid strategy source."
                return {"status": "failed", "error_message": f"Strategy validation failed: {msg}"}
            if job_dir is None:
                return {"status": "failed", "error_message": "Backtest output directory is required for database strategies."}

            artifacts_root = job_dir / "artifacts"
            pkg_dir = artifacts_root / "strategies"
            pkg_dir.mkdir(parents=True, exist_ok=True)
            init_file = pkg_dir / "__init__.py"
            strat_file = pkg_dir / f"{slug}.py"
            init_file.write_text("", encoding="utf-8")
            strat_file.write_text(source_code, encoding="utf-8")
            for f in (init_file, strat_file):
                try:
                    os.chmod(f, 0o444)
                except OSError:
                    pass
            for d in (pkg_dir, artifacts_root):
                try:
                    os.chmod(d, 0o555)
                except OSError:
                    pass
            strategy_spec["artifact_dir"] = f"/backtest-runs/{job_id}/artifacts"
            strategy_spec["module"] = f"strategies.{slug}"

        env = {
            "BACKTEST_PAYLOAD": json.dumps(run_payload),
            "MPLBACKEND": "Agg",
            "MPLCONFIGDIR": "/tmp/matplotlib",
            "XDG_CACHE_HOME": "/tmp",
            "HOME": "/tmp",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
        }
        if job_dir is not None:
            env["BACKTEST_OUTPUT_PATH"] = f"/backtest-runs/{job_id}/result.json"

        container = client.containers.run(
            os.getenv("TRADING_NODE_IMAGE", "conductor-trading-node:latest"),
            command=["python", "-m", "trading_node.backtest"],
            name=f"conductor-backtest-{job_id}", detach=True,
            environment=env,
            volumes=volumes,
            network_mode="none", read_only=True, tmpfs={"/tmp": "size=256m"},
            mem_limit="2g", nano_cpus=1_000_000_000, pids_limit=256,
            user="65534:65534", cap_drop=["ALL"], security_opt=["no-new-privileges"],
            labels={"conductor.role": "backtest", "conductor.backtest_id": job_id},
            log_config=docker.types.LogConfig(type="json-file", config={"max-size": "10m", "max-file": "1"}),
        )
        exit_status = container.wait(timeout=int(os.getenv("BACKTEST_TIMEOUT_SECONDS", "120")))
        logs = container.logs(tail=50).decode("utf-8", errors="replace")
        if exit_status["StatusCode"] != 0:
            raise RuntimeError(f"Backtest process exited with code {exit_status['StatusCode']}.")

        if job_dir is not None:
            result_file = job_dir / "result.json"
            if result_file.is_file():
                size = result_file.stat().st_size
                if size > MAX_RESULT_BYTES:
                    raise RuntimeError(f"Backtest output exceeds size limit ({size} bytes).")
                result = json.loads(result_file.read_text(encoding="utf-8"))
                if result.get("status") in {"completed", "failed"}:
                    return result

        for line in reversed(logs.splitlines()):
            if line.startswith(RESULT_PREFIX):
                result = json.loads(line[len(RESULT_PREFIX):])
                if result.get("status") in {"completed", "failed"}:
                    return result
        raise RuntimeError("Backtest process exited without returning a result.")
    except ImageNotFound:
        return {"status": "failed", "error_message": "Trading image is missing. Build it with docker compose -f conductor-core/docker-compose.yml --profile build build trading-node."}
    except Exception as exc:
        logger.exception("Backtest %s failed", job_id)
        return {"status": "failed", "error_message": str(exc)[:2000]}
    finally:
        if container is not None:
            try:
                container.remove(force=True)
            except NotFound:
                pass
            except Exception:
                logger.exception("Could not remove backtest container %s", job_id)
        if job_dir is not None:
            _cleanup_dir(job_dir)


def recover_interrupted(client: Any, *, output_dir: str | None = None) -> None:
    for container in client.containers.list(all=True, filters={"label": "conductor.role=backtest"}):
        container.remove(force=True)
    if output_dir:
        base_dir = Path(output_dir)
        if base_dir.is_dir():
            for child in base_dir.iterdir():
                if child.is_dir():
                    _cleanup_dir(child)
                else:
                    child.unlink(missing_ok=True)
    with SessionLocal() as db:
        db.execute(update(BacktestJob).where(BacktestJob.status == "running").values(
            status="failed", error_message="Backtest interrupted by a worker restart. Submit a new run.",
            completed_at=datetime.now(timezone.utc),
        ))
        db.commit()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    client = docker.from_env()
    try:
        # Resolve the host bind path / output volume from this container so Compose works from
        # any checkout, including with a remote Docker daemon.
        source = os.getenv("BACKTEST_CATALOG_HOST_PATH")
        output_dir = os.getenv("BACKTEST_OUTPUT_DIR", "/backtest-runs")
        output_volume = os.getenv("BACKTEST_OUTPUT_VOLUME")
        own = None
        if not source or not output_volume:
            own = client.containers.get(socket.gethostname())
        if not source and own is not None:
            source = next(m["Source"] for m in own.attrs["Mounts"] if m["Destination"] == "/catalog")
        if not output_volume and own is not None:
            match = next((m for m in own.attrs["Mounts"] if m["Destination"] == output_dir), None)
            if match is not None:
                output_volume = match.get("Name") or match.get("Source")
        with engine.connect() as lock:
            if not lock.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK_ID}):
                raise RuntimeError("Another backtest worker already owns the queue.")
            lock.commit()
            recover_interrupted(client, output_dir=output_dir)
            logger.info("Backtest worker ready; catalog=%s output_volume=%s", source, output_volume)
            while True:
                # Losing this connection releases the advisory lock. Exit and
                # recover rather than continuing without exclusive ownership.
                lock.execute(text("SELECT 1"))
                lock.commit()
                claimed = claim_job()
                if claimed is None:
                    time.sleep(2)
                    continue
                job_id, payload = claimed
                result = execute_job(
                    client, job_id, payload, source,
                    output_dir=output_dir, output_volume=output_volume,
                )
                finish_job(job_id, result)
                logger.info("Backtest %s %s", job_id, result["status"])
    finally:
        client.close()


if __name__ == "__main__":
    main()
