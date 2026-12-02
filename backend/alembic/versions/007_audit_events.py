"""Append-only audit history after Phase 9."""
from alembic import op
import sqlalchemy as sa

revision = '007_audit_events'
down_revision = '006_broker_profiles_and_modes'
branch_labels = depends_on = None


def upgrade():
    op.create_table('audit_events',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('user_id', sa.Uuid(), nullable=True),
        sa.Column('action', sa.String(64), nullable=False),
        sa.Column('resource_type', sa.String(32), nullable=False),
        sa.Column('resource_id', sa.String(255), nullable=True),
        sa.Column('outcome', sa.String(32), nullable=False),
        sa.Column('request_id', sa.String(128), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index('ix_audit_events_user_created_id', 'audit_events', ['user_id', 'created_at', 'id'])
    op.create_index('ix_audit_events_created_id', 'audit_events', ['created_at', 'id'])
    op.execute("""CREATE FUNCTION reject_audit_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'audit_events is append-only'; END; $$""")
    op.execute('CREATE TRIGGER audit_events_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_events FOR EACH STATEMENT EXECUTE FUNCTION reject_audit_mutation()')


def downgrade():
    op.drop_table('audit_events')
    op.execute('DROP FUNCTION reject_audit_mutation()')
