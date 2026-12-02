"""Real worker imports; fake node/loop prevents any broker connection or order."""
import json
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from trading_node.bootstrap import load_bootstrap
from trading_node.runtime import WorkerState, _handle_command


@pytest.mark.parametrize('via_file', [False, True])
def test_bootstrap_file_and_environment(monkeypatch, tmp_path, via_file):
    payload = dict(node_id='fixture', user_id='alice', trader_id='TEST-001', control_host='127.0.0.1', control_port=9011, trading_mode='paper', broker={'adapter': 'bybit', 'config': {'testnet': True}}, strategy={'module': 'strategies.fixture', 'class_name': 'Fixture', 'config_class': 'FixtureConfig', 'config': {'period': 5}})
    monkeypatch.delenv('CONDUCTOR_BOOTSTRAP', raising=False)
    monkeypatch.setenv('CONDUCTOR_BOOTSTRAP_JSON', json.dumps(payload))
    if via_file:
        path = tmp_path / 'bootstrap.json'
        path.write_text(json.dumps(payload))
        monkeypatch.setenv('CONDUCTOR_BOOTSTRAP', str(path))
        monkeypatch.setenv('CONDUCTOR_BOOTSTRAP_JSON', 'invalid')
    bootstrap = load_bootstrap()
    assert bootstrap.node_id == 'fixture'
    assert bootstrap.control_port == 9011
    assert bootstrap.trading_mode == 'paper'
    assert bootstrap.strategy.config == {'period': 5}
    assert bootstrap.broker.config == {'testnet': True}


def test_command_protocol_state_scheduling_and_json():
    strategy = SimpleNamespace(is_running=False, state=SimpleNamespace(name='STOPPED'))
    node, loop = Mock(), Mock()
    node.trader.strategies.return_value = [SimpleNamespace(id='fixture', **vars(strategy))]
    state = WorkerState()
    def command(cmd):
        return _handle_command(cmd, loop=loop, node=node, strategy_id='fixture', state=state, stop_event=threading.Event())
    with patch('trading_node.runtime._get_strategy', return_value=strategy):
        assert command('run') == 'OK strategy start requested'
        assert loop.call_soon_threadsafe.call_count == 1
        assert command('halt') == 'ERROR strategy already stopped'
        strategy.is_running = True
        assert command('run') == 'ERROR strategy already running'
        assert command('halt') == 'OK strategy stop requested'
        loop.call_soon_threadsafe.assert_called_with(node.trader.stop_strategy, 'fixture')
        with patch('trading_node.runtime._strategy_label', return_value='running'):
            assert command('status') == 'OK strategy=running'
        for verb, marker in [('summary', 'SUMMARY'), ('snapshot', 'SNAPSHOT')]:
            with patch(f'trading_node.runtime._run_{verb}_on_loop', return_value={'node_id': 'fixture'}) as build:
                response = command(verb)
                assert json.loads(response.removeprefix('OK ' + marker + ' ')) == {'node_id': 'fixture'}
                build.assert_called_once()
        assert command('snapshot -1') == 'ERROR invalid snapshot limit'
        assert command('snapshot nope') == 'ERROR invalid snapshot limit'
        assert command('unknown').startswith('ERROR unknown command')
        state.shutting_down = True
        assert command('run').startswith('ERROR')


def test_tcp_server_normalizes_commands_and_returns_newline_frames():
    import socket
    from trading_node.runtime import _control_server
    from shared.node_control import send_node_command
    ready = threading.Event()
    stop = threading.Event()
    address = []
    original_socket = socket.socket

    class ListeningSocket(original_socket):
        def listen(self, backlog):
            super().listen(backlog)
            address.append(self.getsockname())
            ready.set()

    strategy = SimpleNamespace(is_running=False)
    loop = Mock()
    node = Mock()
    with patch('trading_node.runtime.socket.socket', ListeningSocket), patch('trading_node.runtime._get_strategy', return_value=strategy), patch('trading_node.runtime._strategy_label', return_value='stopped'), patch('trading_node.runtime._run_summary_on_loop', return_value={'node_id': 'fixture'}), patch('trading_node.runtime._run_snapshot_on_loop', return_value={'node_id': 'fixture'}):
        worker = threading.Thread(target=_control_server, kwargs=dict(loop=loop, node=node, strategy_id='fixture', state=WorkerState(), stop_event=stop, host='127.0.0.1', port=0), daemon=True)
        worker.start()
        try:
            assert ready.wait(5), 'control server did not bind'
            host, port = address[0]
            assert send_node_command(host, port, ' STATUS ') == 'OK strategy=stopped'
            assert send_node_command(host, port, 'run') == 'OK strategy start requested'
            strategy.is_running = True
            assert send_node_command(host, port, 'halt') == 'OK strategy stop requested'
            for verb in ('summary', 'snapshot'):
                reply = send_node_command(host, port, verb)
                assert json.loads(reply.split(' ', 2)[2]) == {'node_id': 'fixture'}
            assert send_node_command(host, port, 'bogus').startswith('ERROR unknown command')
        finally:
            stop.set()
            worker.join(3)
            assert not worker.is_alive()


def test_snapshot_strategy_state_before_first_run_and_lifecycle():
    from nautilus_trader.common.enums import ComponentState
    from trading_node.snapshot import build_node_snapshot, build_node_summary

    node = Mock()
    node.trader_id = 'CONDUCTOR-TEST'
    node.is_running.return_value = True
    node.cache = None
    node.portfolio = None
    node.kernel = SimpleNamespace(
        loop=object(),
        data_engine=SimpleNamespace(is_running=True),
        exec_engine=SimpleNamespace(is_running=True),
        risk_engine=SimpleNamespace(is_running=True),
    )

    strategy = SimpleNamespace(
        id='RunningPing-000',
        state=ComponentState.READY,
        is_running=False,
        is_stopped=False,
        is_degraded=False,
        is_faulted=False,
        is_disposed=False,
        order_id_count=0,
        indicators_initialized=False,
        config=SimpleNamespace(__dict__={}),
        registered_indicators=[],
    )
    node.trader.strategies.return_value = [strategy]
    snap = build_node_snapshot(node, strategy_id='RunningPing-000', node_id='tn-1', user_id='alice')
    summary = build_node_summary(node, strategy_id='RunningPing-000', node_id='tn-1', user_id='alice')
    assert snap['strategy']['state'] == 'stopped'
    assert snap['health']['strategy_state'] == 'stopped'
    assert summary['strategy']['state'] == 'stopped'

    cases = [
        (dict(state=ComponentState.RUNNING, is_running=True, is_stopped=False, is_degraded=False, is_faulted=False, is_disposed=False), 'running'),
        (dict(state=ComponentState.STOPPED, is_running=False, is_stopped=True, is_degraded=False, is_faulted=False, is_disposed=False), 'stopped'),
        (dict(state=ComponentState.STARTING, is_running=False, is_stopped=False, is_degraded=False, is_faulted=False, is_disposed=False), 'starting'),
        (dict(state=ComponentState.DEGRADED, is_running=False, is_stopped=False, is_degraded=True, is_faulted=False, is_disposed=False), 'degraded'),
        (dict(state=ComponentState.DISPOSED, is_running=False, is_stopped=False, is_degraded=False, is_faulted=False, is_disposed=True), 'disposed'),
        (dict(state=ComponentState.FAULTED, is_running=False, is_stopped=False, is_degraded=False, is_faulted=True, is_disposed=False), 'faulted'),
    ]
    for attrs, expected in cases:
        for k, v in attrs.items():
            setattr(strategy, k, v)
        assert build_node_summary(node, strategy_id='RunningPing-000', node_id='tn-1', user_id='alice')['strategy']['state'] == expected

    node.trader.strategies.return_value = []
    assert build_node_summary(node, strategy_id='RunningPing-000', node_id='tn-1', user_id='alice')['strategy']['state'] == 'missing'


def test_run_node_skips_stop_strategy_when_not_running():
    import asyncio
    from trading_node.bootstrap import BrokerBootstrap, StrategyBootstrap, TradingNodeBootstrap
    from trading_node.runtime import _run_node

    loop = asyncio.new_event_loop()
    try:
        strategy = SimpleNamespace(id='RunningPing-000', is_running=False)
        node = Mock()
        node.trader.strategies.return_value = [strategy]
        node.kernel.loop = loop

        async def noop_start():
            return None

        node.kernel.start_async = noop_start

        def done_task(*_a, **_kw):
            fut = loop.create_future()
            fut.set_result(None)
            return fut

        for eng in (node.kernel.data_engine, node.kernel.risk_engine, node.kernel.exec_engine):
            eng.get_cmd_queue_task = done_task
            eng.get_req_queue_task = done_task
            eng.get_res_queue_task = done_task
            eng.get_data_queue_task = done_task
            eng.get_evt_queue_task = done_task

        bs = TradingNodeBootstrap(
            node_id='tn-1',
            user_id='alice',
            trader_id='CONDUCTOR-TEST',
            control_host='127.0.0.1',
            control_port=0,
            broker=BrokerBootstrap(adapter='bybit', config={}),
            strategy=StrategyBootstrap(module='strategies.running_ping', class_name='RunningPing', config_class='RunningPingConfig'),
        )
        with patch('trading_node.runtime.threading.Thread'):
            loop.run_until_complete(_run_node(node, 'RunningPing-000', bs))
        node.trader.stop_strategy.assert_not_called()

        strategy.is_running = True
        with patch('trading_node.runtime.threading.Thread'):
            loop.run_until_complete(_run_node(node, 'RunningPing-000', bs))
        node.trader.stop_strategy.assert_called_once_with('RunningPing-000')
    finally:
        loop.close()
