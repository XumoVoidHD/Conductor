"""No Docker daemon access: all runtime boundaries are mocked."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from conductor_node.registry import NodeRegistry, RunningNode
from conductor_node.schemas import ConductorCommand
from conductor_node.handlers import CommandHandler
from conductor_node.reconcile import reconcile_registry


def node(port=9000):
    return RunningNode('fixture', 'alice', 'localhost', port, 'bybit', '/unused', 'subprocess', process=Mock(poll=Mock(return_value=0)), deploy_status='STOPPED')


def test_concurrent_ports_stopped_reservation_release_and_exhaustion():
    registry = NodeRegistry()
    with ThreadPoolExecutor(max_workers=8) as pool:
        ports = list(pool.map(lambda _: registry.allocate_control_port(None, runtime='subprocess'), range(50)))
    assert len(set(ports)) == 50
    registry.add(node())
    with pytest.raises(ValueError, match='already in use'):
        registry.allocate_control_port(9000, runtime='subprocess')
    registry.remove('fixture')
    assert registry.allocate_control_port(9000, runtime='subprocess') == 9000
    registry.release_control_port(9000)
    assert registry.allocate_control_port(9000, runtime='subprocess') == 9000
    small = NodeRegistry()
    small.configure_port_base(65535)
    assert small.allocate_control_port(None, runtime='subprocess') == 65535
    with pytest.raises(ValueError, match='no free'):
        small.allocate_control_port(None, runtime='subprocess')


def test_reconciliation_recovers_stopped_owner_and_port(tmp_path):
    container = SimpleNamespace(labels={'conductor.node_id': 'fixture', 'conductor.user_id': 'alice', 'conductor.control_port': '9033'}, status='exited', id='test-container', reload=lambda: None, attrs={})
    registry = NodeRegistry()
    with patch('conductor_node.reconcile.list_trading_node_containers', return_value=[container]), patch('conductor_node.docker_runtime.is_container_alive', return_value=False):
        assert reconcile_registry(registry, nodes_dir=tmp_path) == 1
        recovered = registry.get('fixture')
        assert recovered.user_id == 'alice'
        assert recovered.deploy_status == 'STOPPED'
        assert recovered.control_port == 9033
        assert registry.allocate_control_port(None, runtime='subprocess') == 9034
        assert reconcile_registry(registry, nodes_dir=tmp_path) == 1
        assert len(registry.list_all()) == 1


@pytest.mark.parametrize('command,payload,message', [('unknown', {}, 'unknown command'), ('run', {}, 'node_id is required'), ('deploy', {}, 'payload.broker'), ('deploy', {'broker': {'adapter': 'unsupported', 'config': {'x': 1}}, 'strategy': {'module': 'm', 'class_name': 'S', 'config_class': 'C'}}, 'unsupported broker')])
def test_handler_validation(command, payload, message):
    with patch('conductor_node.handlers.spawn_trading_node') as spawn:
        event = CommandHandler(NodeRegistry()).handle(ConductorCommand(command, user_id='alice', payload=payload))
        assert event.status == 'error'
        assert message in event.message
        spawn.assert_not_called()


def test_handler_denies_other_owner_before_runtime_call():
    registry = NodeRegistry()
    registry.add(node())
    handler = CommandHandler(registry)
    with patch('conductor_node.handlers.start_trading_node') as start, patch('conductor_node.handlers.stop_trading_node') as stop:
        for action in ['run', 'stop', 'delete', 'status', 'halt']:
            event = handler.handle(ConductorCommand(action, user_id='bob', node_id='fixture'))
            assert event.status == 'error'
            assert 'does not belong' in event.message
        start.assert_not_called()
        stop.assert_not_called()
