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
