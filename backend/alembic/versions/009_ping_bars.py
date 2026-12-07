"""Register the log-only PingBars strategy without replacing existing registrations."""

from alembic import op

revision = "009_ping_bars"
down_revision = "008_strategy_presets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""INSERT INTO strategies
        (id, slug, name, description, module, class_name, config_class,
         default_config, requires_market_data, is_global, source_url, source_path)
        VALUES ('93998862-224f-41d8-9d8a-f774fe14dd8c', 'ping_bars', 'PingBars',
        'Logs every received bar. No orders.', 'strategies.ping_bars',
        'PingBars', 'PingBarsConfig',
        '{"instrument_id": "BTCUSDT-LINEAR.BYBIT", "bar_type": "BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL"}'::jsonb,
        true, true, 'local://strategies', 'ping_bars.py')
        ON CONFLICT (slug) DO NOTHING""")


def downgrade() -> None:
    # Preserve registrations and references from saved presets/deployments.
    pass
