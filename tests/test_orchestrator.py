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


def test_restart_returns_initializing_without_blocking_wait_for_control():
    from conductor_node.deploy import restart_trading_node

    docker_node = RunningNode('fixture', 'alice', 'conductor-fixture', 9000, 'bybit', '/unused', 'docker', container_id='cid-1', deploy_status='STOPPED')
    docker_node.is_alive = Mock(return_value=True)
    registry = NodeRegistry()
    registry.add(docker_node)
    handler = CommandHandler(registry)

    with (
        patch('conductor_node.docker_runtime.container_exists', return_value=True),
        patch('conductor_node.deploy.restart_trading_node_container') as restart_ctr,
        patch('conductor_node.control_client.wait_for_control', side_effect=AssertionError('must not block on wait_for_control')) as wait_ctrl,
        patch('conductor_node.handlers.is_control_ready', return_value=False),
    ):
        event = handler.handle(ConductorCommand('restart', user_id='alice', node_id='fixture'))
        assert event.status == 'ok'
        assert event.data['status'] == 'Initializing'
        assert event.data['deploy_status'] == 'INITIALIZING'
        assert event.data['ready'] is False
        restart_ctr.assert_called_once_with('cid-1')
        wait_ctrl.assert_not_called()

    sub_node = RunningNode('sub-1', 'alice', '127.0.0.1', 9001, 'bybit', '/tmp/b.json', 'subprocess', process=Mock(poll=Mock(return_value=0)), deploy_status='STOPPED')
    registry.add(sub_node)
    new_proc = Mock(poll=Mock(return_value=None))
    with (
        patch('conductor_node.deploy.stop_trading_node') as stop_sub,
        patch('conductor_node.deploy.subprocess.Popen', return_value=new_proc) as popen_sub,
        patch('conductor_node.control_client.wait_for_control', side_effect=AssertionError('must not block on wait_for_control')),
        patch('conductor_node.handlers.is_control_ready', return_value=False),
    ):
        sub_event = handler.handle(ConductorCommand('restart', user_id='alice', node_id='sub-1'))
        assert sub_event.status == 'ok'
        assert sub_event.data['status'] == 'Initializing'
        assert sub_event.data['deploy_status'] == 'INITIALIZING'
        stop_sub.assert_called_once_with(sub_node, graceful=True)
        popen_sub.assert_called_once()

    # Failed startup/restart: exited subprocess transitions to Stopped immediately.
    new_proc.poll.return_value = 1
    failed_sub = handler.handle(ConductorCommand('status', user_id='alice', node_id='sub-1'))
    assert failed_sub.data['status'] == 'Stopped'
    assert failed_sub.data['deploy_status'] == 'STOPPED'

    # Eventual readiness when control port comes up.
    with (
        patch('conductor_node.handlers.is_control_ready', return_value=True),
        patch('conductor_node.handlers.send_control_command', return_value='OK strategy=stopped'),
    ):
        ready_event = handler.handle(ConductorCommand('status', user_id='alice', node_id='fixture'))
        assert ready_event.data['status'] == 'Ready'
        assert ready_event.data['deploy_status'] == 'READY'
        assert docker_node.initializing_since is None

    # Dead docker container past startup grace period transitions to Stopped instead of hanging Initializing.
    docker_node.mark_initializing()
    docker_node.initializing_since -= 60.0
    docker_node.is_alive = Mock(return_value=False)
    failed_docker = handler.handle(ConductorCommand('status', user_id='alice', node_id='fixture'))
    assert failed_docker.data['status'] == 'Stopped'
    assert failed_docker.data['deploy_status'] == 'STOPPED'
