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


def test_snapshot_serializes_nautilus_enums_as_names_and_handles_canceled_orders():
    from nautilus_trader.common.enums import ComponentState
    from nautilus_trader.model.enums import (
        AccountType,
        AssetClass,
        InstrumentClass,
        OrderSide,
        OrderStatus,
        OrderType,
        PositionSide,
    )
    from nautilus_trader.model.identifiers import ClientOrderId, InstrumentId, PositionId, StrategyId
    from nautilus_trader.model.objects import Price, Quantity
    from trading_node.runtime import _StreamTee
    from trading_node.snapshot import _enum_str, _to_jsonable, build_node_snapshot

    inflight_order = SimpleNamespace(
        client_order_id=ClientOrderId('O-1'),
        venue_order_id=None,
        instrument_id=InstrumentId.from_str('BTCUSDT-LINEAR.BYBIT'),
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        status=OrderStatus.SUBMITTED,
        quantity=Quantity.from_str('0.001'),
        filled_qty=Quantity.from_str('0.000'),
        leaves_qty=Quantity.from_str('0.001'),
        price=None,
        avg_px=0.0,
        strategy_id=StrategyId('HelloBars-000'),
    )
    filled_order = SimpleNamespace(
        client_order_id=ClientOrderId('O-3'),
        venue_order_id='V-3',
        instrument_id=InstrumentId.from_str('BTCUSDT-LINEAR.BYBIT'),
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        status=OrderStatus.FILLED,
        quantity=Quantity.from_str('0.001'),
        filled_qty=Quantity.from_str('0.001'),
        leaves_qty=Quantity.from_str('0.000'),
        price=None,
        avg_px=59500.0,
        ts_last=123456,
        strategy_id=StrategyId('HelloBars-000'),
    )
    canceled_order = SimpleNamespace(
        client_order_id=ClientOrderId('O-2'),
        venue_order_id='V-2',
        instrument_id=InstrumentId.from_str('BTCUSDT-LINEAR.BYBIT'),
        side=OrderSide.SELL,
        order_type=OrderType.LIMIT,
        status=OrderStatus.CANCELED,
        quantity=Quantity.from_str('0.001'),
        filled_qty=Quantity.from_str('0.000'),
        leaves_qty=Quantity.from_str('0.000'),
        price=Price.from_str('60000.0'),
        avg_px=None,
        strategy_id=StrategyId('HelloBars-000'),
    )
    open_position = SimpleNamespace(
        id=PositionId('P-1'),
        instrument_id=InstrumentId.from_str('BTCUSDT-LINEAR.BYBIT'),
        side=PositionSide.LONG,
        quantity=Quantity.from_str('0.001'),
        peak_qty=Quantity.from_str('0.001'),
        avg_px_open=59500.0,
        avg_px_close=None,
        realized_pnl=None,
        unrealized_pnl=None,
        ts_opened=1,
        ts_closed=None,
        is_open=True,
        is_closed=False,
    )
    account = SimpleNamespace(
        id='BYBIT-UNIFIED',
        account_type=AccountType.MARGIN,
        base_currency='USDT',
        balances=lambda: {},
    )
    instrument = SimpleNamespace(
        id=InstrumentId.from_str('BTCUSDT-LINEAR.BYBIT'),
        raw_symbol='BTCUSDT',
        asset_class=AssetClass.CRYPTOCURRENCY,
        instrument_class=InstrumentClass.SWAP,
        price_precision=2,
        size_precision=3,
        price_increment=Price.from_str('0.01'),
        size_increment=Quantity.from_str('0.001'),
        multiplier=1,
    )

    cache = Mock()
    cache.positions_open.return_value = [open_position]
    cache.positions_closed.return_value = []
    cache.orders_open.return_value = []
    cache.orders_closed.return_value = [canceled_order, filled_order]
    cache.orders_inflight.return_value = [inflight_order]
    cache.orders.return_value = [inflight_order, canceled_order, filled_order]
    cache.accounts.return_value = [account]
    cache.instruments.return_value = [instrument]
    cache.bar_types.return_value = []
    cache.positions_open_count.return_value = 1
    cache.positions_closed_count.return_value = 0
    cache.orders_open_count.return_value = 0
    cache.orders_closed_count.return_value = 2

    node = Mock()
    node.trader_id = 'CONDUCTOR-TEST'
    node.is_running.return_value = True
    node.cache = cache
    node.portfolio = None
    node.trader.strategies.return_value = [
        SimpleNamespace(
            id='HelloBars-000',
            state=ComponentState.RUNNING,
            is_running=True,
            is_stopped=False,
            is_degraded=False,
            is_faulted=False,
            is_disposed=False,
            order_id_count=3,
            indicators_initialized=True,
            config=SimpleNamespace(__dict__={}),
            registered_indicators=[],
        ),
    ]
    node.kernel = SimpleNamespace(
        loop=object(),
        data_engine=SimpleNamespace(is_running=True),
        exec_engine=SimpleNamespace(is_running=True),
        risk_engine=SimpleNamespace(
            is_running=True,
            state=ComponentState.RUNNING,
            trading_state=None,
            is_bypassed=False,
            is_degraded=False,
            is_faulted=False,
            command_count=3,
            event_count=3,
            max_notionals_per_order=lambda: {},
            max_order_submit_rate='100/00:00:01',
            max_order_modify_rate='100/00:00:01',
        ),
    )

    snap = build_node_snapshot(node, strategy_id='HelloBars-000', node_id='tn-1', user_id='alice')
    assert snap['orders']['inflight'][0]['side'] == 'BUY'
    assert snap['orders']['inflight'][0]['order_type'] == 'MARKET'
    assert snap['orders']['inflight'][0]['status'] == 'SUBMITTED'
    assert snap['orders']['closed'][0]['side'] == 'SELL'
    assert snap['orders']['closed'][0]['order_type'] == 'LIMIT'
    assert snap['orders']['closed'][0]['status'] == 'CANCELED'
    assert snap['fills'][0]['side'] == 'BUY'
    assert snap['fills'][0]['status'] == 'FILLED'
    assert snap['positions']['open'][0]['side'] == 'LONG'
    assert snap['balances'][0]['account_type'] == 'MARGIN'
    assert snap['instruments'][0]['asset_class'] == 'CRYPTOCURRENCY'
    assert snap['instruments'][0]['instrument_class'] == 'SWAP'
    assert snap['risk']['state'] == 'RUNNING'

    assert _enum_str(SimpleNamespace(name='NON_ENUM')) != 'NON_ENUM'
    assert _to_jsonable({'side': OrderSide.BUY, 'n': 1, 'flag': True}) == {'side': 'BUY', 'n': 1, 'flag': True}

    orig = SimpleNamespace(write=lambda d: len(d), flush=lambda: None, isatty=lambda: False, encoding='utf-8', fileno=lambda: 1)
    pub = SimpleNamespace(publish_log=Mock())
    tee = _StreamTee(orig, pub, level='INFO')
    assert tee.encoding == 'utf-8'
    assert tee.fileno() == 1
    tee.write('hello\n')
    pub.publish_log.assert_called_once_with('hello', level='INFO')


def test_snapshot_calls_indicators_initialized_and_serializes_struct_config() -> None:
    from decimal import Decimal
    from nautilus_trader.common.enums import ComponentState
    from strategies.ema_cross import EmaCross, EmaCrossConfig
    from trading_node.snapshot import build_node_snapshot

    cfg = EmaCrossConfig(
        instrument_id='BTCUSDT-LINEAR.BYBIT',
        bar_type='BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL',
        trade_size=Decimal('0.001'),
        fast_ema_period=2,
        slow_ema_period=3,
    )
    strat = EmaCross(cfg)
    assert strat.indicators_initialized() is False

    node = Mock()
    node.trader_id = 'TRADER-1'
    node.is_running.return_value = True
    node.cache = None
    node.portfolio = None
    node.kernel = SimpleNamespace(
        loop=object(),
        data_engine=SimpleNamespace(is_running=True),
        exec_engine=SimpleNamespace(is_running=True),
        risk_engine=SimpleNamespace(is_running=True),
    )
    node.trader.strategies.return_value = [strat]

    snap = build_node_snapshot(node, strategy_id=strat.id, node_id='tn-1', user_id='alice')
    assert snap['strategy']['indicators_initialized'] is False
    assert snap['strategy']['config']['fast_ema_period'] == 2
    assert snap['strategy']['config']['slow_ema_period'] == 3
    assert snap['strategy']['config']['trade_size'] == '0.001'

    callable_strat = SimpleNamespace(
        id='Custom-000',
        state=ComponentState.RUNNING,
        is_running=True,
        is_stopped=False,
        is_degraded=False,
        is_faulted=False,
        is_disposed=False,
        order_id_count=0,
        indicators_initialized=lambda: True,
        config=cfg,
        registered_indicators=[],
    )
    node.trader.strategies.return_value = [callable_strat]
    snap2 = build_node_snapshot(node, strategy_id='Custom-000', node_id='tn-1', user_id='alice')
    assert snap2['strategy']['indicators_initialized'] is True
    assert snap2['strategy']['config']['instrument_id'] == 'BTCUSDT-LINEAR.BYBIT'

    bool_strat = SimpleNamespace(
        id='Bool-000',
        state=ComponentState.RUNNING,
        is_running=True,
        is_stopped=False,
        is_degraded=False,
        is_faulted=False,
        is_disposed=False,
        order_id_count=0,
        indicators_initialized=False,
        config=SimpleNamespace(foo='bar'),
        registered_indicators=[],
    )
    node.trader.strategies.return_value = [bool_strat]
    snap3 = build_node_snapshot(node, strategy_id='Bool-000', node_id='tn-1', user_id='alice')
    assert snap3['strategy']['indicators_initialized'] is False
    assert snap3['strategy']['config'] == {'foo': 'bar'}


def test_ema_and_rsi_cross_error_messages_and_fill_logging() -> None:
    from decimal import Decimal
    import pytest
    from nautilus_trader.model.enums import OrderSide
    from strategies.ema_cross import EmaCross, EmaCrossConfig
    from strategies.rsi_cross import RsiCross, RsiCrossConfig

    with pytest.raises(ValueError, match='config.fast_ema_period=10 must be less than config.slow_ema_period=5'):
        EmaCross(
            EmaCrossConfig(
                instrument_id='BTCUSDT-LINEAR.BYBIT',
                bar_type='BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL',
                trade_size=Decimal('0.001'),
                fast_ema_period=10,
                slow_ema_period=5,
            ),
        )
    with pytest.raises(ValueError, match='config.fast_rsi_period=10 must be less than config.slow_rsi_period=5'):
        RsiCross(
            RsiCrossConfig(
                instrument_id='BTCUSDT-LINEAR.BYBIT',
                bar_type='BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL',
                trade_size=Decimal('0.001'),
                fast_rsi_period=10,
                slow_rsi_period=5,
            ),
        )

    event = SimpleNamespace(order_side=OrderSide.BUY, last_qty='0.001', last_px='50000.0')
    for cls in (EmaCross, RsiCross):
        fake_log = Mock()
        cls.on_order_filled(SimpleNamespace(log=fake_log), event)
        fake_log.info.assert_called_once_with('Fill: BUY 0.001 @ 50000.0')


def test_standard_strategies_validation_and_fill_logging() -> None:
    from decimal import Decimal
    import pytest
    from nautilus_trader.model.enums import OrderSide
    from strategies.bollinger_reversion import BollingerReversion, BollingerReversionConfig
    from strategies.donchian_breakout import DonchianBreakout, DonchianBreakoutConfig
    from strategies.macd_cross import MacdCross, MacdCrossConfig

    with pytest.raises(ValueError, match='config.fast_period=30 must be less than config.slow_period=20'):
        MacdCross(
            MacdCrossConfig(
                instrument_id='ETHUSDT-PERP.BINANCE',
                bar_type='ETHUSDT-PERP.BINANCE-4-HOUR-LAST-EXTERNAL',
                trade_size=Decimal('0.05'),
                fast_period=30,
                slow_period=20,
            ),
        )
    with pytest.raises(ValueError, match='config.exit_period=30 must be less than or equal to config.entry_period=20'):
        DonchianBreakout(
            DonchianBreakoutConfig(
                instrument_id='BTCUSDT-PERP.BINANCE',
                bar_type='BTCUSDT-PERP.BINANCE-4-HOUR-LAST-EXTERNAL',
                trade_size=Decimal('0.002'),
                entry_period=20,
                exit_period=30,
            ),
        )

    bb = BollingerReversion(
        BollingerReversionConfig(
            instrument_id='ETHUSDT-PERP.BINANCE',
            bar_type='ETHUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL',
            trade_size=Decimal('0.05'),
        ),
    )
    assert bb.bb.period == 50
    assert bb.bb.k == 2.5

    event = SimpleNamespace(order_side=OrderSide.BUY, last_qty='0.05', last_px='3000.0')
    for cls in (MacdCross, BollingerReversion, DonchianBreakout):
        fake_log = Mock()
        cls.on_order_filled(SimpleNamespace(log=fake_log), event)
        fake_log.info.assert_called_once_with('Fill: BUY 0.05 @ 3000.0')


def test_snapshot_resolves_callable_unrealized_pnl_commissions_and_closed_fields() -> None:
    from nautilus_trader.common.enums import ComponentState
    from nautilus_trader.model.enums import OrderSide, OrderStatus, OrderType, PositionSide
    from nautilus_trader.model.identifiers import ClientOrderId, InstrumentId, PositionId, StrategyId
    from nautilus_trader.model.objects import Money, Price, Quantity
    from nautilus_trader.model.currencies import USDT
    from trading_node.snapshot import build_node_snapshot

    inst_id = InstrumentId.from_str('BTCUSDT-PERP.BINANCE')
    mark_price = Price.from_str('50500.00')

    open_pos = SimpleNamespace(
        id=PositionId('P-OPEN-1'),
        instrument_id=inst_id,
        entry=OrderSide.BUY,
        side=PositionSide.LONG,
        quantity=Quantity.from_str('0.002'),
        peak_qty=Quantity.from_str('0.002'),
        avg_px_open=50000.0,
        avg_px_close=None,
        realized_pnl=Money(0, USDT),
        unrealized_pnl=lambda px: Money(float(px) - 50000.0, USDT),
        realized_return=0.0,
        commissions=lambda: [Money(0.25, USDT)],
        duration_ns=None,
        opening_order_id=ClientOrderId('O-1'),
        closing_order_id=None,
        ts_opened=1_700_000_000_000_000_000,
        ts_closed=None,
        is_open=True,
        is_closed=False,
    )
    closed_pos = SimpleNamespace(
        id=PositionId('P-CLOSED-1'),
        instrument_id=inst_id,
        entry=OrderSide.SELL,
        side=PositionSide.FLAT,
        quantity=Quantity.from_str('0.000'),
        peak_qty=Quantity.from_str('0.004'),
        avg_px_open=51000.0,
        avg_px_close=50000.0,
        realized_pnl=Money(4.0, USDT),
        unrealized_pnl=lambda _px: Money(999.0, USDT),
        realized_return=0.0196,
        commissions=lambda: [Money(0.4, USDT), Money(0.4, USDT)],
        duration_ns=120_000_000_000,
        opening_order_id=ClientOrderId('O-2'),
        closing_order_id=ClientOrderId('O-3'),
        ts_opened=1_700_000_100_000_000_000,
        ts_closed=1_700_000_220_000_000_000,
        is_open=False,
        is_closed=True,
    )
    order = SimpleNamespace(
        client_order_id=ClientOrderId('O-1'),
        venue_order_id='V-1',
        position_id=PositionId('P-OPEN-1'),
        instrument_id=inst_id,
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        status=OrderStatus.FILLED,
        quantity=Quantity.from_str('0.002'),
        filled_qty=Quantity.from_str('0.002'),
        leaves_qty=Quantity.from_str('0.000'),
        price=None,
        avg_px=50000.0,
        ts_init=1_700_000_000_000_000_000,
        ts_last=1_700_000_000_500_000_000,
        commissions=lambda: [Money(0.25, USDT)],
        strategy_id=StrategyId('EmaCross-000'),
    )

    cache = Mock()
    cache.positions_open.return_value = [open_pos]
    cache.positions_closed.return_value = [closed_pos]
    cache.orders_open.return_value = []
    cache.orders_closed.return_value = [order]
    cache.orders_inflight.return_value = []
    cache.orders.return_value = [order]
    cache.accounts.return_value = []
    cache.instruments.return_value = [SimpleNamespace(id=inst_id, venue=inst_id.venue)]
    cache.bar_types.return_value = []
    cache.price.return_value = mark_price
    cache.positions_open_count.return_value = 1
    cache.positions_closed_count.return_value = 1
    cache.orders_open_count.return_value = 0
    cache.orders_closed_count.return_value = 1

    node = Mock()
    node.trader_id = 'CONDUCTOR-TEST'
    node.is_running.return_value = True
    node.cache = cache
    node.portfolio = None
    node.trader.strategies.return_value = [
        SimpleNamespace(
            id='EmaCross-000',
            state=ComponentState.RUNNING,
            is_running=True,
            is_stopped=False,
            is_degraded=False,
            is_faulted=False,
            is_disposed=False,
            order_id_count=3,
            indicators_initialized=True,
            config=SimpleNamespace(__dict__={}),
            registered_indicators=[],
        ),
    ]
    node.kernel = SimpleNamespace(
        loop=object(),
        data_engine=SimpleNamespace(is_running=True),
        exec_engine=SimpleNamespace(is_running=True),
        risk_engine=SimpleNamespace(is_running=True),
    )

    snap = build_node_snapshot(node, strategy_id='EmaCross-000', node_id='tn-1', user_id='alice')
    open_ser = snap['positions']['open'][0]
    assert open_ser['entry'] == 'BUY'
    assert open_ser['unrealized_pnl'] == '500.00000000 USDT'
    assert open_ser['commissions'] == ['0.25000000 USDT']

    closed_ser = snap['positions']['closed'][0]
    assert closed_ser['entry'] == 'SELL'
    assert closed_ser['side'] == 'FLAT'
    assert closed_ser['peak_qty'] == '0.004'
    assert closed_ser['unrealized_pnl'] is None
    assert closed_ser['duration_ns'] == '120000000000'
    assert closed_ser['realized_return'] == pytest.approx(0.0196)
    assert closed_ser['commissions'] == ['0.40000000 USDT', '0.40000000 USDT']

    ord_ser = snap['orders']['closed'][0]
    assert ord_ser['position_id'] == 'P-OPEN-1'
    assert ord_ser['ts_init'] == '1700000000000000000'
    assert ord_ser['ts_last'] == '1700000000500000000'
    assert ord_ser['commissions'] == ['0.25000000 USDT']


def test_snapshot_collects_and_dedups_closed_position_snapshots() -> None:
    from nautilus_trader.model.enums import OrderSide, PositionSide
    from trading_node.snapshot import build_node_snapshot

    closed_cycle_1 = SimpleNamespace(
        id='BTCUSDT-PERP.BINANCE-BOTH-uuid1',
        instrument_id='BTCUSDT-PERP.BINANCE',
        strategy_id='EmaCross-000',
        account_id='BINANCE-USDT_FUTURES-master',
        side=PositionSide.FLAT,
        entry=OrderSide.BUY,
        is_open=False,
        is_closed=True,
        quantity='0.0000',
        peak_qty='0.0020',
        avg_px_open=47000.0,
        avg_px_close=47100.0,
        realized_pnl='0.12000000 USDT',
        unrealized_pnl=lambda price=None: None,
        realized_return=0.001,
        commissions=lambda: ['0.04000000 USDT', '0.04000000 USDT'],
        duration_ns=60_000_000_000,
        ts_opened=1_700_000_000_000_000_000,
        ts_closed=1_700_000_060_000_000_000,
        opening_order_id='O-1',
        closing_order_id='O-2',
    )
    # Duplicate cycle appearing in positions_closed as well
    dup_cycle_1 = SimpleNamespace(**{**closed_cycle_1.__dict__, 'id': 'BTCUSDT-PERP.BINANCE-BOTH'})
    open_snap = SimpleNamespace(
        id='BTCUSDT-PERP.BINANCE-BOTH-open',
        instrument_id='BTCUSDT-PERP.BINANCE',
        side=PositionSide.LONG,
        is_open=True,
        is_closed=False,
        ts_closed=None,
    )

    cache = SimpleNamespace(
        positions_open=lambda: [],
        positions_closed=lambda: [dup_cycle_1],
        position_snapshots=lambda: [closed_cycle_1, open_snap],
        positions_open_count=lambda: 0,
        positions_closed_count=lambda: 0,
        orders_open=lambda: [],
        orders_closed=lambda: [],
        orders_inflight=lambda: [],
        orders_open_count=lambda: 0,
        orders_closed_count=lambda: 0,
        accounts=lambda: [],
        instruments=lambda: [],
        orders=lambda: [],
        bar_types=lambda: [],
        price=lambda *a, **kw: None,
        quote_tick=lambda *a, **kw: None,
        trade_tick=lambda *a, **kw: None,
    )
    node = Mock()
    node.trader_id = 'TRADER-1'
    node.is_running.return_value = True
    node.cache = cache
    node.portfolio = None
    node.trader.strategies.return_value = []
    node.kernel = SimpleNamespace(
        loop=object(),
        data_engine=SimpleNamespace(is_running=True),
        exec_engine=SimpleNamespace(is_running=True),
        risk_engine=SimpleNamespace(is_running=True),
    )

    snap = build_node_snapshot(node, strategy_id='EmaCross-000', node_id='tn-1', user_id='alice')
    assert len(snap['positions']['closed']) == 1
    assert snap['positions']['closed_count'] == 1
    assert snap['positions']['closed'][0]['realized_pnl'] == '0.12000000 USDT'


def test_emergency_halt_cancels_orders_closes_positions_and_stops_strategy() -> None:
    from trading_node.runtime import _emergency_halt_strategy

    primary = Mock()
    primary.id = 'Strat-000'
    primary.is_running = True

    cache = SimpleNamespace(
        orders_open=lambda: [
            SimpleNamespace(instrument_id='BTCUSDT-PERP.BINANCE', strategy_id='Strat-000'),
            SimpleNamespace(instrument_id='BTCUSDT-PERP.BINANCE', strategy_id='Strat-000'),
        ],
        positions_open=lambda: [
            SimpleNamespace(instrument_id='ETHUSDT-PERP.BINANCE', strategy_id='Strat-000'),
        ],
    )
    node = Mock()
    node.trader.strategies.return_value = [primary]
    node.cache = cache

    state = WorkerState()
    loop = Mock()
    loop.call_soon_threadsafe.side_effect = lambda fn: fn()

    with patch('trading_node.runtime._get_strategy', return_value=primary):
        reply = _handle_command(
            'emergency_halt',
            loop=loop,
            node=node,
            strategy_id='Strat-000',
            state=state,
            stop_event=threading.Event(),
        )
    assert reply == 'OK emergency halt requested'
    primary.cancel_all_orders.assert_called_once_with('BTCUSDT-PERP.BINANCE')
    primary.close_all_positions.assert_called_once_with('ETHUSDT-PERP.BINANCE')
    node.trader.stop_strategy.assert_called_once_with('Strat-000')

    # Verify no_flatten skips order cancellation and position closing while still stopping.
    primary.reset_mock()
    node.trader.stop_strategy.reset_mock()
    _emergency_halt_strategy(node, 'Strat-000', flatten=False)
    primary.cancel_all_orders.assert_not_called()
    primary.close_all_positions.assert_not_called()
    node.trader.stop_strategy.assert_called_once_with('Strat-000')
