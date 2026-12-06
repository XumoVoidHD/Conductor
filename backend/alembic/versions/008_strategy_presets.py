"""Private reusable strategy configuration presets."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "008_strategy_presets"
down_revision = "007_audit_events"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "strategy_presets",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column(
            "user_id",
            sa.UUID(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "strategy_id",
            sa.UUID(),
            sa.ForeignKey("strategies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("config", JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "user_id", "strategy_id", "name", name="uq_strategy_preset_name"
        ),
    )
    op.create_index("ix_strategy_presets_user_id", "strategy_presets", ["user_id"])
    op.create_index(
        "ix_strategy_presets_strategy_id", "strategy_presets", ["strategy_id"]
    )
    # Do not replace an existing registration with the same slug.
    op.get_bind().exec_driver_sql("""INSERT INTO strategies
        (id, slug, name, description, module, class_name, config_class, default_config, requires_market_data, is_global, source_url, source_path)
        VALUES ('de35b389-d8fc-4d19-9d80-3760f139feea', 'rsi_cross', 'RsiCross',
        'Long-only fast/slow RSI crossover on 1-minute bars.', 'strategies.rsi_cross', 'RsiCross', 'RsiCrossConfig',
        '{"instrument_id":"BTCUSDT-LINEAR.BYBIT","bar_type":"BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL","trade_size":"0.001","fast_rsi_period":7,"slow_rsi_period":14,"request_historical_bars":true,"close_positions_on_stop":true}'::jsonb,
        true, true, 'local://strategies', 'rsi_cross.py') ON CONFLICT (slug) DO NOTHING""")


def downgrade():
    op.drop_table("strategy_presets")
