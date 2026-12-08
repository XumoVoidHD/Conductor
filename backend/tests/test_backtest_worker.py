"""Queue lifecycle, output volume handling, and report API persistence tests."""
import json
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest
from docker.errors import ImageNotFound
from requests.exceptions import ReadTimeout

from app.db.models import BacktestJob, BacktestReport, Strategy, User
from app.services import backtest_worker as worker
from test_api_contracts import account


@pytest.fixture
def queued_job(db_factory, monkeypatch):
    monkeypatch.setattr(worker, "SessionLocal", db_factory)
    with db_factory() as db:
        user = User(username="backtest-owner", email="backtest@example.com", password_hash="unused")
        strategy = Strategy(slug="ping_bars", name="PingBars", module="strategies.ping_bars",
                            class_name="PingBars", config_class="PingBarsConfig",
                            source_url="local://strategies", source_path="ping_bars.py")
        db.add_all([user, strategy])
        db.flush()
        job = BacktestJob(user_id=user.id, strategy_id=strategy.id, strategy_slug=strategy.slug,
                          strategy_name=strategy.name, symbol="BTCUSDT", timeframe="1h",
                          start_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
                          end_date=datetime(2026, 12, 2, tzinfo=timezone.utc), initial_balance=10000)
        db.add(job)
        db.commit()
        return job.id


def test_claim_and_complete_job_persists_and_replaces_report(queued_job, db_factory):
    job_id, payload = worker.claim_job()
    assert job_id == str(queued_job)
    assert payload["strategy"]["class_name"] == "PingBars"
    assert worker.claim_job() is None
    with db_factory() as db:
        assert db.get(BacktestJob, queued_job).status == "running"

    report_payload = {
        "quantstats_html": "<html><body>Report</body></html>",
        "metrics": {"sharpe": 1.25, "total_trades": 2},
        "equity_curve": [{"timestamp": "2026-12-01T00:00:00+00:00", "balance": 10000.0, "unrealized_pnl": 0.0, "equity": 10000.0, "return_pct": 0.0, "drawdown_pct": 0.0}],
        "trades": [{"position_id": "pos-1", "side": "LONG", "status": "CLOSED", "realized_pnl": 25.0}],
        "fills": [{"client_order_id": "ord-1", "side": "BUY"}],
        "report_error": None,
    }
    worker.finish_job(
        job_id,
        {
            "status": "completed",
            "result_summary": {"bars_processed": 24},
            "report": report_payload,
        },
    )
    with db_factory() as db:
        job = db.get(BacktestJob, queued_job)
        assert job.status == "completed"
        assert job.result_summary == {"bars_processed": 24}
        assert job.completed_at is not None
        assert job.error_message is None
        report = db.get(BacktestReport, queued_job)
        assert report is not None
        assert report.quantstats_html == "<html><body>Report</body></html>"
        assert report.metrics["sharpe"] == 1.25
        assert len(report.trades) == 1
        assert len(report.fills) == 1

        # Re-queueing and claiming clears any stale report before re-run.
        job.status = "queued"
        db.commit()

    worker.claim_job()
    with db_factory() as db:
        assert db.get(BacktestReport, queued_job) is None


def test_execute_job_reads_output_file_and_cleans_up():
    with tempfile.TemporaryDirectory() as tmp_dir:
        expected = {
            "status": "completed",
            "result_summary": {"bars_processed": 24},
            "report": {
                "quantstats_html": "<html><body>QuantStats</body></html>",
                "metrics": {"sharpe": 1.5},
                "equity_curve": [],
                "trades": [],
                "fills": [],
            },
        }
        client = Mock()
        container = Mock()

        def fake_run(*args, **kwargs):
            env = kwargs["environment"]
            assert env["BACKTEST_OUTPUT_PATH"] == "/backtest-runs/test-job/result.json"
            assert kwargs["volumes"]["conductor-backtest-runs"] == {"bind": "/backtest-runs", "mode": "rw"}
            result_file = Path(tmp_dir) / "test-job" / "result.json"
            result_file.write_text(json.dumps(expected), encoding="utf-8")
            container.wait.return_value = {"StatusCode": 0}
            container.logs.return_value = (
                worker.RESULT_PREFIX + json.dumps({"status": "completed", "output_file": env["BACKTEST_OUTPUT_PATH"]})
            ).encode()
            return container

        client.containers.run.side_effect = fake_run
        result = worker.execute_job(
            client,
            "test-job",
            {"strategy": {"source_url": "local://strategies"}},
            "/data/catalog",
            output_dir=tmp_dir,
            output_volume="conductor-backtest-runs",
        )
        assert result == expected
        container.remove.assert_called_once_with(force=True)
        assert not (Path(tmp_dir) / "test-job").exists()


def test_runner_returns_missing_data_failure_and_cleans_up():
    client = Mock()
    container = client.containers.run.return_value
    expected = {"status": "failed", "error_message": "Missing November candles"}
    container.wait.return_value = {"StatusCode": 0}
    container.logs.return_value = (worker.RESULT_PREFIX + json.dumps(expected)).encode()
    result = worker.execute_job(client, "test-job", {"strategy": {"source_url": "local://strategies"}}, "/data/catalog")
    assert result == expected
    container.remove.assert_called_once_with(force=True)
    assert client.containers.run.call_args.kwargs["network_mode"] == "none"


def test_timeout_terminates_container():
    client = Mock()
    container = client.containers.run.return_value
    container.wait.side_effect = ReadTimeout("Execution timed out")
    result = worker.execute_job(client, "test-job", {"strategy": {"source_url": "local://strategies"}}, "/data/catalog")
    assert result["status"] == "failed"
    assert "timed out" in result["error_message"]
    container.remove.assert_called_once_with(force=True)


def test_missing_image_returns_build_instructions():
    client = Mock()
    client.containers.run.side_effect = ImageNotFound("missing")
    result = worker.execute_job(client, "test-job", {"strategy": {"source_url": "local://strategies"}}, "/data/catalog")
    assert result["status"] == "failed"
    assert "build trading-node" in result["error_message"]


@pytest.mark.asyncio
async def test_backtest_report_api_ownership_and_payload(api, db_factory):
    client, _ = api
    owner, owner_headers = await account(client, "report-owner")
    _, other_headers = await account(client, "report-other")

    with db_factory() as db:
        strategy = Strategy(
            slug="ema_cross",
            name="EmaCross",
            module="strategies.ema_cross",
            class_name="EmaCross",
            config_class="EmaCrossConfig",
            source_url="local://strategies",
            source_path="ema_cross.py",
        )
        db.add(strategy)
        db.flush()
        job = BacktestJob(
            user_id=uuid.UUID(owner["id"]),
            strategy_id=strategy.id,
            strategy_slug=strategy.slug,
            strategy_name=strategy.name,
            symbol="BTCUSDT",
            timeframe="1h",
            start_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
            end_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
            initial_balance=10000.0,
            status="completed",
            result_summary={"bars_processed": 720, "total_trades": 2},
        )
        db.add(job)
        db.flush()
        db.add(
            BacktestReport(
                job_id=job.id,
                quantstats_html="<html><body>Tearsheet</body></html>",
                metrics={"sharpe": 0.9, "total_trades": 2},
                equity_curve=[
                    {"timestamp": "2026-11-01T00:00:00+00:00", "balance": 10000.0, "unrealized_pnl": 0.0, "equity": 10000.0, "return_pct": 0.0, "drawdown_pct": 0.0}
                ],
                trades=[{"position_id": "pos-1", "side": "LONG", "status": "CLOSED", "realized_pnl": 42.5}],
                fills=[{"client_order_id": "ord-1", "side": "BUY"}],
            )
        )
        db.commit()
        job_id = str(job.id)

    listed = await client.get("/api/v1/backtests", headers=owner_headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["backtests"][0]["has_report"] is True

    fetched = await client.get(f"/api/v1/backtests/{job_id}/report", headers=owner_headers)
    assert fetched.status_code == 200, fetched.text
    body = fetched.json()
    assert body["has_report"] is True
    assert body["job"]["id"] == job_id
    assert body["quantstats_html"] == "<html><body>Tearsheet</body></html>"
    assert body["metrics"]["sharpe"] == 0.9
    assert len(body["trades"]) == 1
    assert len(body["fills"]) == 1
    assert len(body["equity_curve"]) == 1

    forbidden = await client.get(f"/api/v1/backtests/{job_id}/report", headers=other_headers)
    assert forbidden.status_code == 404
